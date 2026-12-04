# -*- coding: utf-8 -*-
# GNU General Public License v2.0 (see COPYING or https://www.gnu.org/licenses/gpl-2.0.txt)

from __future__ import absolute_import, division, unicode_literals
from traceback import format_exc
from xbmc import Monitor
from api import Api
from playbackmanager import PlaybackManager
from player import UpNextPlayer
from statichelper import to_unicode
from utils import clear_setting_cache, decode_json, get_property, get_setting_bool, is_repeat_one, kodi_version_major, log as ulog


class UpNextMonitor(Monitor):
    """Service monitor for Kodi"""
    _poll_delay = 1
    _cached_file = None
    _cached_total_time = None
    _cached_external_checked = False

    def __init__(self):
        """Constructor for Monitor"""
        Monitor.__init__(self)
        self._poll_delay = 1
        self._cached_file = None
        self._cached_total_time = None
        self._cached_external_checked = False
        self.api = Api(monitor=self)
        # Use a single player instance: every xbmc.Player instance receives
        # (and handles) all player callbacks on the service thread
        self.player = UpNextPlayer()
        self.player.monitor = self
        self.playback_manager = PlaybackManager(player=self.player, monitor=self)

    def clear_playback_cache(self):
        """Clear cached per-file playback invariants."""
        self._cached_file = None
        self._cached_total_time = None
        self._cached_external_checked = False

    def reset_poll_delay(self):
        """Reset poll delay so seeks and speed changes are noticed promptly."""
        self._poll_delay = 1

    def log(self, msg, level=1, *args):  # pylint: disable=keyword-arg-before-vararg
        """Log wrapper"""
        ulog(msg, *args, name=self.__class__.__name__, level=level)

    def run(self):
        """Main service loop"""
        self.log('Service started', 0)

        while not self.abortRequested():
            # Check every second while idle or inside the notification
            # window; _check_playback stretches this (up to 2s) while an
            # episode is far from the notification time
            if self.waitForAbort(self._poll_delay):
                # Abort was requested while waiting. We should exit
                break
            self._poll_delay = 1

            try:
                self.player.check_video_due()
                self._check_playback()
            except Exception:  # pylint: disable=broad-except
                # Never let an unexpected error kill the service: log the
                # traceback, stop tracking current playback, and keep monitoring.
                self.log('Unexpected error in service loop:\n%s', 0, format_exc())
                self._reset_after_error()

        self.log('Service stopped', 0)

    def _reset_after_error(self):
        """Best-effort cleanup after an unexpected error in the service loop"""
        self.clear_playback_cache()
        self.reset_poll_delay()
        for cleanup in (self.player.disable_tracking,
                        self.playback_manager.demo.hide,
                        self.playback_manager.close_popup,
                        self.player.reset_queue,
                        self.api.reset_addon_data):
            try:
                cleanup()
            except Exception:  # pylint: disable=broad-except
                self.log('Cleanup after error failed:\n%s', 0, format_exc())

    def _check_playback(self):  # pylint: disable=too-many-branches,too-many-return-statements
        """Check the current playback and launch Up Next when due"""
        if not self.player.is_tracking():
            return

        if bool(get_property('PseudoTVRunning') == 'True'):
            self.player.disable_tracking()
            self.clear_playback_cache()
            self.playback_manager.demo.hide()
            return

        if get_setting_bool('disableNextUp', cache=True):
            # Next Up is disabled
            self.player.disable_tracking()
            self.clear_playback_cache()
            self.playback_manager.demo.hide()
            return

        if not self._cached_external_checked:
            # Method isExternalPlayer() was added in Kodi v18 onward
            if kodi_version_major() >= 18 and self.player.isExternalPlayer():
                self.log('Up Next tracking stopped, external player detected', 2)
                self.player.disable_tracking()
                self.clear_playback_cache()
                self.playback_manager.demo.hide()
                return
            self._cached_external_checked = True

        last_file = self.player.get_last_file()
        current_file = self._cached_file
        if current_file is None:
            try:
                current_file = to_unicode(self.player.getPlayingFile())
            except RuntimeError:
                self.log('Up Next tracking stopped, failed player.getPlayingFile()', 2)
                self.player.disable_tracking()
                self.clear_playback_cache()
                self.playback_manager.demo.hide()
                return

            if (current_file.startswith((
                    'bluray://', 'dvd://', 'udf://', 'iso9660://', 'cdda://'))
                    or current_file.endswith((
                        '.bdmv', '.iso', '.ifo'))):
                self.log('Up Next tracking stopped, Blu-ray/DVD/CD playing', 2)
                self.player.disable_tracking()
                self.clear_playback_cache()
                self.playback_manager.demo.hide()
                return
            self._cached_file = current_file

        if last_file and last_file == current_file:
            # Already processed this playback before
            return

        total_time = self._cached_total_time
        if total_time is None:
            try:
                total_time = self.player.getTotalTime()
            except RuntimeError:
                self.log('Up Next tracking stopped, failed player.getTotalTime()', 2)
                self.player.disable_tracking()
                self.clear_playback_cache()
                self.playback_manager.demo.hide()
                return

            if total_time <= 0:
                self.log('Up Next tracking stopped, no file is playing', 2)
                self.player.disable_tracking()
                self.clear_playback_cache()
                self.playback_manager.demo.hide()
                return
            self._cached_total_time = total_time

        self.playback_manager.handle_demo(current_file, total_time)

        try:
            play_time = self.player.getTime()
        except RuntimeError:
            self.log('Up Next tracking stopped, failed player.getTime()', 2)
            self.player.disable_tracking()
            self.clear_playback_cache()
            self.playback_manager.demo.hide()
            return

        notification_time = self.api.notification_time(total_time=total_time)
        if total_time - play_time > notification_time:
            # Media has not reached notification time yet: poll again shortly
            # before notification time (capped at 2s so seeks are noticed promptly)
            remaining = total_time - play_time - notification_time
            self._poll_delay = min(2, max(1, remaining))
            return

        if is_repeat_one():
            # Kodi plays the current item again: no popup and nothing queued.
            # Checked every tick, so turning repeat off later shows Up Next.
            return

        self.player.set_last_file(current_file)
        self.log('Show notification as episode (of length %d secs) ends in %d secs', 2, total_time, notification_time)
        if self.playback_manager.launch_up_next():
            # Playback moved back before the notification time, keep tracking
            return
        self.log('Up Next style autoplay succeeded', 2)
        self.player.disable_tracking()
        self.clear_playback_cache()

    def onSettingsChanged(self):  # pylint: disable=invalid-name
        """Settings changed event handler, re-read the cached settings"""
        clear_setting_cache()

    def onNotification(self, sender, method, data):  # pylint: disable=invalid-name
        """Notification event handler for accepting data from add-ons"""
        if not method.endswith('upnext_data'):  # Method looks like Other.upnext_data
            return

        decoded_data, encoding = decode_json(data)
        if decoded_data is None:
            self.log('Received data from sender %s is not JSON', 2, sender)
            return

        decoded_data.update(id='%s_play_action' % sender.replace('.SIGNAL', ''))
        self.api.addon_data_received(decoded_data, encoding=encoding)
        self.clear_playback_cache()
        self.reset_poll_delay()
        self.player.enable_tracking()
        self.player.reset_queue()
