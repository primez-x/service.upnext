# -*- coding: utf-8 -*-
# GNU General Public License v2.0 (see COPYING or https://www.gnu.org/licenses/gpl-2.0.txt)

from __future__ import absolute_import, division, unicode_literals
from xbmc import PlayList
from api import Api
from player import UpNextPlayer
from state import State
from utils import log as ulog


class PlayItem:
    _shared_state = {}

    def __init__(self, player=None):
        self.__dict__ = self._shared_state
        self.api = Api()
        # Share the service's player: every xbmc.Player instance receives all player callbacks
        self.player = player or UpNextPlayer()
        self.state = State()

    def log(self, msg, level=2, *args):  # pylint: disable=keyword-arg-before-vararg
        ulog(msg, *args, name=self.__class__.__name__, level=level)

    def get_playlist_position(self):
        """Function to get current playlist playback position"""

        playlist = PlayList(self.api.get_playlistid())
        position = playlist.getposition()
        # A playlist with only one element has no next item and PlayList().getposition() starts counting from zero
        if playlist.size() > 1 and position < (playlist.size() - 1):
            # Return 1 based index value
            return position + 1
        return False

    def get_next(self):
        """Get next episode to play, based on current video source"""

        episode = None
        source = None
        position = self.get_playlist_position()
        has_addon_data = self.api.has_addon_data()

        # Next video from addon data
        if has_addon_data:
            episode = self.api.handle_addon_lookup_of_next_episode()
            current_episode = self.api.handle_addon_lookup_of_current_episode() or {}
            self.state.current_episode_id = current_episode.get('episodeid')
            if self.state.current_tv_show_id != current_episode.get('tvshowid'):
                self.log('Change in TV show ID: last: %s / current: %s', 2, self.state.current_tv_show_id, current_episode.get('tvshowid'))
                self.state.current_tv_show_id = current_episode.get('tvshowid')
                self.state.played_in_a_row = 1
            source = 'addon' if not position else 'playlist'

        # Next video from non-addon playlist
        elif position:
            episode = self.api.get_next_in_playlist(position)
            source = 'playlist'

        # Next video from Kodi library
        else:
            current_file = self.player.get_last_file()
            # Get the active player
            result = self.api.get_now_playing()
            if not self.handle_now_playing_result(result):
                self.log('Could not determine the playing library episode', 1)
                return None, None
            # Get the next episode from Kodi
            episode = self.api.handle_kodi_lookup_of_episode(
                self.state.tv_show_id, current_file, self.state.include_watched, self.state.current_episode_id,
                current_season=getattr(self.state, 'current_season', None),
            )
            source = 'library'

        return episode, source

    def handle_now_playing_result(self, result):
        """Update state from Player.GetItem result. Return True when a library episode is playing"""
        if not result or not result.get('result'):
            return False

        item = result.get('result').get('item') or {}
        if item.get('type') != 'episode':
            return False

        self.state.tv_show_id = item.get('tvshowid')
        if int(self.state.tv_show_id) == -1:
            current_show_title = item.get('showtitle')
            self.state.tv_show_id = self.api.showtitle_to_id(title=current_show_title)
            self.log('Fetched missing tvshowid %s', 2, self.state.tv_show_id)
            if int(self.state.tv_show_id) == -1:
                return False

        # Player.GetItem names the library episode playing; only look it up by
        # season and episode number when it does not
        current_episode_id = item.get('id')
        if not current_episode_id or int(current_episode_id) <= 0:
            current_episode_id = self.api.get_episode_id(
                showid=str(self.state.tv_show_id),
                show_episode=item.get('episode'),
                show_season=item.get('season'),
            )
        self.state.current_episode_id = current_episode_id
        self.state.current_season = item.get('season')
        if self.state.current_tv_show_id != self.state.tv_show_id:
            self.log('Change in TV show ID: last: %s / current: %s', 2, self.state.current_tv_show_id, self.state.tv_show_id)
            self.state.current_tv_show_id = self.state.tv_show_id
            self.state.played_in_a_row = 1
        return True
