# -*- coding: utf-8 -*-
# GNU General Public License v2.0 (see COPYING or https://www.gnu.org/licenses/gpl-2.0.txt)

from __future__ import absolute_import, division, unicode_literals
from datetime import datetime
from platform import machine
from time import time
from xbmc import Player
from xbmcgui import WindowXMLDialog
from statichelper import from_unicode
from utils import get_setting_bool, get_setting_int, localize, localize_date, localize_time

ACTION_PLAYER_STOP = 13
ACTION_NAV_BACK = 92
OS_MACHINE = machine()
PROGRESS_PERCENT_STEP = 0.4


def focus_default_control(dialog, play_mode):
    """Focus the configured action across button and grouplist layouts."""
    try:
        if play_mode == 1:
            control = dialog.getControl(3013)
        else:
            try:
                control = dialog.getControl(20)
            except RuntimeError:
                control = dialog.getControl(3012)
        dialog.setFocus(control)
    except RuntimeError:
        if play_mode == 1:
            # A skin without a safe cancel control must not default to Watch Now.
            dialog.cancel = True
            dialog.close()


class UpNext(WindowXMLDialog):
    item = None
    cancel = False
    watchnow = False
    progress_step_size = 0
    current_progress_percent = 100
    progress_control = None
    player = None
    _progress_checked = False
    _last_progress_percent = None
    _last_remaining_text = None
    _last_endtime_text = None
    _last_endtime_minute = None

    def __init__(self, *args, **kwargs):
        self.player = kwargs.pop('player', None)
        self.action_exitkeys_id = [10, 13]
        self.progress_control = None
        self._progress_checked = False
        self._last_progress_percent = None
        self._last_remaining_text = None
        self._last_endtime_text = None
        self._last_endtime_minute = None
        if OS_MACHINE[0:5] == 'armv7':
            WindowXMLDialog.__init__(self)
        else:
            WindowXMLDialog.__init__(self, *args, **kwargs)

    def onInit(self):  # pylint: disable=invalid-name
        self.set_info()
        self.prepare_progress_control()

        try:
            self.getControl(3013).setLabel(localize(
                30033 if get_setting_bool('stopAfterClose', cache=True) else 30034))
        except RuntimeError:  # A skin can omit the close control.
            pass
        focus_default_control(self, get_setting_int('autoPlayMode', cache=True))

    def set_info(self):
        # Provider-supplied items may omit season/episode/art; never let
        # incomplete data crash the popup
        item = self.item or {}
        episode_info = '{season}x{episode}.'.format(
            season=item.get('season', ''), episode=item.get('episode', ''))
        if item.get('rating') is None:
            rating = ''
        else:
            try:
                rating = str(round(float(item.get('rating')), 1))
            except (TypeError, ValueError):
                rating = ''

        if self.item is not None:
            art = item.get('art') or {}
            self.setProperty('fanart', art.get('tvshow.fanart', ''))
            self.setProperty('landscape', art.get('tvshow.landscape', ''))
            self.setProperty('clearart', art.get('tvshow.clearart', ''))
            self.setProperty('clearlogo', art.get('tvshow.clearlogo', ''))
            self.setProperty('poster', art.get('tvshow.poster', ''))
            self.setProperty('thumb', art.get('thumb', ''))
            self.setProperty('plot', self.item.get('plot', ''))
            self.setProperty('tvshowtitle', self.item.get('showtitle', ''))
            self.setProperty('title', self.item.get('title', ''))
            self.setProperty('season', str(self.item.get('season', '')))
            self.setProperty('episode', str(self.item.get('episode', '')))
            self.setProperty('seasonepisode', episode_info)
            self.setProperty('year', localize_date(self.item.get('firstaired', '')))
            self.setProperty('rating', rating)
            self.setProperty('playcount', str(self.item.get('playcount', 0)))
            self.setProperty('runtime', str(self.item.get('runtime', '')))

    def prepare_progress_control(self):
        self._progress_checked = True
        try:
            self.progress_control = self.getControl(3014)
        except RuntimeError:  # Occurs when skin does not include progress control
            self.progress_control = None
        else:
            self._last_progress_percent = self.current_progress_percent
            self.progress_control.setPercent(self.current_progress_percent)  # pylint: disable=no-member,useless-suppression

    def set_item(self, item):
        self.item = item

    def set_progress_step_size(self, progress_step_size):
        self.progress_step_size = progress_step_size

    def update_progress_control(self, remaining=None, runtime=None, period=None):
        if remaining is not None and period:
            # From the real time left, so slow ticks and seeks inside the
            # window don't make the bar drift from the countdown
            self.current_progress_percent = min(100.0, max(0.0, 100.0 * remaining / period))
        else:
            self.current_progress_percent = max(0.0, self.current_progress_percent - self.progress_step_size)
        if self.progress_control is None and not self._progress_checked:
            self.prepare_progress_control()
        if self.progress_control is not None:
            last_percent = self._last_progress_percent
            if (last_percent is None
                    or abs(self.current_progress_percent - last_percent) >= PROGRESS_PERCENT_STEP
                    or (self.current_progress_percent in (0.0, 100.0) and self.current_progress_percent != last_percent)):
                self._last_progress_percent = self.current_progress_percent
                self.progress_control.setPercent(self.current_progress_percent)  # pylint: disable=no-member,useless-suppression

        if remaining is not None:
            remaining_text = '%02d' % remaining
            if remaining_text != self._last_remaining_text:
                self._last_remaining_text = remaining_text
                self.setProperty('remaining', from_unicode(remaining_text))
        if runtime:
            end_ts = time() + runtime
            end_minute = int(end_ts // 60)
            if end_minute != self._last_endtime_minute:
                self._last_endtime_minute = end_minute
                endtime_text = localize_time(datetime.fromtimestamp(end_ts))
                if endtime_text != self._last_endtime_text:
                    self._last_endtime_text = endtime_text
                    self.setProperty('endtime', from_unicode(endtime_text))

    def set_cancel(self, cancel):
        self.cancel = cancel

    def is_cancel(self):
        return self.cancel

    def set_watch_now(self, watchnow):
        self.watchnow = watchnow

    def is_watch_now(self):
        return self.watchnow

    def onFocus(self, controlId):  # pylint: disable=invalid-name
        pass

    def doAction(self):  # pylint: disable=invalid-name
        pass

    def closeDialog(self):  # pylint: disable=invalid-name
        self.close()

    def onClick(self, controlId):  # pylint: disable=invalid-name
        if controlId == 3012:  # Watch now
            self.set_watch_now(True)
            self.close()
        elif controlId == 3013:  # Close / Stop
            self.set_cancel(True)
            if get_setting_bool('stopAfterClose', cache=True):
                (self.player or Player()).stop()
            self.close()

    def onAction(self, action):  # pylint: disable=invalid-name
        if action == ACTION_PLAYER_STOP:
            self.close()
        elif action == ACTION_NAV_BACK:
            self.set_cancel(True)
            self.close()
