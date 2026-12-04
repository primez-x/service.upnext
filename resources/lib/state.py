# -*- coding: utf-8 -*-
# GNU General Public License v2.0 (see COPYING or https://www.gnu.org/licenses/gpl-2.0.txt)

from __future__ import absolute_import, division, unicode_literals
from utils import get_setting_bool, get_setting_int


# keeps track of the state parameters
class State:
    _shared_state = {}

    def __init__(self):
        self.__dict__ = self._shared_state
        if not self._shared_state:
            self.reset()

    def reset(self):
        """Clear playback state and refresh playback settings."""
        self.play_mode = get_setting_int('autoPlayMode', cache=True)
        self.include_watched = get_setting_bool('includeWatched', cache=True)
        self.current_tv_show_id = None
        self.current_episode_id = None
        self.current_season = None
        self.tv_show_id = None
        self.played_in_a_row = 1
        self.last_file = None
        self.demo_file = None
        self.track = False
        self.pause = False
        self.queued = False
        self.playing_next = False
        # Set while the Up Next / Still Watching popup is shown
        self.popup_active = False
        # The file reached its end while the popup was shown
        self.ended_during_popup = False
