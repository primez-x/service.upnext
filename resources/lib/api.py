# -*- coding: utf-8 -*-
# GNU General Public License v2.0 (see COPYING or https://www.gnu.org/licenses/gpl-2.0.txt)

from __future__ import absolute_import, division, unicode_literals
from xbmc import Monitor, PLAYLIST_VIDEO, PLAYLIST_MUSIC
from utils import event, get_int, get_setting_bool, get_setting_int, jsonrpc, log as ulog


class Api:  # pylint: disable=too-many-public-methods
    """Main API class"""
    _shared_state = {}
    _playerid_cache = None
    _playlistid_cache = None
    # Playlist ID and identity of the confirmed add-on-owned entry.
    queued_item = None

    PLAYER_PLAYLIST = {
        'video': PLAYLIST_VIDEO,  # 1
        'audio': PLAYLIST_MUSIC   # 0
    }

    def __init__(self, monitor=None):
        """Constructor for Api class"""
        self.__dict__ = self._shared_state
        self.data = {}
        self.encoding = 'base64'
        if monitor is not None:
            self.monitor = monitor
        elif 'monitor' not in self._shared_state:
            self.monitor = None

    def _get_monitor(self):
        if getattr(self, 'monitor', None) is None:
            return Monitor()
        return self.monitor

    def log(self, msg, level=2, *args):  # pylint: disable=keyword-arg-before-vararg
        """Log wrapper"""
        ulog(msg, *args, name=self.__class__.__name__, level=level)

    def has_addon_data(self):
        return self.data

    def reset_addon_data(self):
        self.data = {}

    def addon_data_received(self, data, encoding='base64'):
        self.log('addon_data_received called', 2)
        self.data = data
        self.encoding = encoding

    @staticmethod
    def play_kodi_item(episode):
        jsonrpc(method='Player.Open', id=0, params={'item': {'episodeid': episode.get('episodeid')}})

    @staticmethod
    def clear_caches():
        """Invalidate player/playlist ID caches (call when playback stops/ends/errors)."""
        Api._playerid_cache = None
        Api._playlistid_cache = None

    @staticmethod
    def _get_playerid():
        """Function to get active player playerid"""

        # We don't need to actually get playerid everytime, cache and reuse instead
        if Api._playerid_cache is not None:
            return Api._playerid_cache

        # Sometimes Kodi gets confused and uses a music playlist for video content,
        # so get the first active player instead, default to video player.
        result = jsonrpc(method='Player.GetActivePlayers')
        result = [
            player for player in result.get('result', [{}])
            if player.get('type', 'video') in Api.PLAYER_PLAYLIST
        ]

        playerid = get_int(result[0], 'playerid') if result else -1

        if playerid == -1:
            return None

        Api._playerid_cache = playerid
        return playerid

    @staticmethod
    def get_playlistid():
        """Function to get playlistid of active player"""

        if Api._playlistid_cache is not None:
            return Api._playlistid_cache

        playerid = Api._get_playerid()
        if playerid is None:
            return Api.PLAYER_PLAYLIST['video']

        result = jsonrpc(
            method='Player.GetProperties',
            params={
                'playerid': playerid,
                'properties': ['playlistid'],
            }
        )
        Api._playlistid_cache = get_int(
            result.get('result', {}), 'playlistid', Api.PLAYER_PLAYLIST['video']
        )

        return Api._playlistid_cache

    @staticmethod
    def _queue_playlist_items(playlistid):
        """Read a complete playlist snapshot, or None when the RPC fails."""
        try:
            response = jsonrpc(method='Playlist.GetItems', params={
                'playlistid': playlistid,
                'properties': ['file'],
            })
        except (RuntimeError, TypeError, ValueError):
            return None
        if not isinstance(response, dict) or 'error' in response:
            return None
        result = response.get('result')
        if not isinstance(result, dict):
            return None
        items = result.get('items', [])
        limits = result.get('limits')
        if (not isinstance(items, list) or not isinstance(limits, dict)
                or not all(isinstance(item, dict) for item in items)):
            return None
        if (limits.get('start') != 0 or limits.get('end') != len(items)
                or limits.get('total') != len(items)):
            return None
        return items

    @staticmethod
    def _queue_item_positions(items, identity):
        """Find entries with the requested file or library type and ID."""
        if items is None:
            return []
        kind, value = identity
        return [
            position for position, item in enumerate(items)
            if (item.get('file') == value if kind == 'file'
                else item.get('type') == kind and item.get('id') == value)
        ]

    def queue_next_item(self, episode):
        self.queued_item = None
        next_item = {}
        if not self.data:
            episodeid = episode.get('episodeid')
            if episodeid in (None, -1):
                self.log('Not queueing next episode without a valid episodeid', 1)
                return False
            identity = ('episode', episodeid)
            next_item.update(episodeid=episodeid)
        elif self.data.get('play_url'):
            identity = ('file', self.data['play_url'])
            next_item.update(file=self.data['play_url'])
        else:
            return False
        playlistid = Api.get_playlistid()
        before = self._queue_playlist_items(playlistid)
        if before is None:
            return False
        try:
            result = jsonrpc(
                method='Playlist.Add',
                id=0,
                params={
                    'playlistid': playlistid,
                    'item': next_item,
                }
            )
        except (RuntimeError, TypeError, ValueError):
            return False
        if not isinstance(result, dict) or 'error' in result or result.get('result') != 'OK':
            return False
        after = self._queue_playlist_items(playlistid)
        # A pre-existing duplicate remains ambiguous even after another copy disappears.
        if (not self._queue_item_positions(before, identity)
                and len(self._queue_item_positions(after, identity)) == 1):
            self.queued_item = (playlistid, identity)
        return True

    def dequeue_next_item(self):
        """Remove only the uniquely identified entry from the original playlist."""
        queued_item, self.queued_item = self.queued_item, None
        if queued_item is None:
            return False
        playlistid, identity = queued_item
        items = self._queue_playlist_items(playlistid)
        positions = self._queue_item_positions(items, identity)
        if len(positions) != 1:
            return False
        try:
            jsonrpc(
                method='Playlist.Remove',
                id=0,
                params={
                    'playlistid': playlistid,
                    'position': positions[0],
                }
            )
        except (RuntimeError, TypeError, ValueError):
            pass
        return False

    @staticmethod
    def reset_queue():
        """Remove previously played item from video playlist"""
        jsonrpc(
            method='Playlist.Remove',
            id=0,
            params={
                'playlistid': Api.get_playlistid(),
                'position': 0
            }
        )

    def get_next_in_playlist(self, position):
        result = jsonrpc(method='Playlist.GetItems', params={
            'playlistid': Api.get_playlistid(),
            # limits are zero indexed, position is one indexed
            'limits': {'start': position, 'end': position + 1},
            'properties': ['art', 'episode', 'file', 'firstaired',
                           'playcount', 'plot', 'rating', 'runtime', 'season',
                           'showtitle', 'title', 'tvshowid'],
        })

        item = result.get('result', {}).get('items')

        # Don't check if next item is an episode, just use it if it is there
        if not item:  # item.get('type') != 'episode':
            self.log('Error: no next item found in playlist', 1)
            return None
        item = item[0]

        # Playlist item may not have had video info details set
        # Try and populate required details if missing
        if not item.get('title'):
            item['title'] = item.get('label', '')
        item['episodeid'] = get_int(item, 'id')
        item['tvshowid'] = get_int(item, 'tvshowid')
        # If missing season/episode, change to empty string to avoid episode
        # formatting issues ("S-1E-1") in UpNext popup
        if get_int(item, 'season') == -1:
            item['season'] = ''
        if get_int(item, 'episode') == -1:
            item['episode'] = ''

        self.log('Found next item in playlist', 2)
        return item

    def play_addon_item(self):
        if self.data.get('play_url'):
            self.log('Playing the next episode directly', 2)
            jsonrpc(method='Player.Open', params={'item': {'file': self.data.get('play_url')}})
        else:
            self.log('Sending %s data to add-on to play', 2, self.encoding)
            event(message=self.data.get('id'), data=self.data.get('play_info'), sender='upnextprovider', encoding=self.encoding)

    def handle_addon_lookup_of_next_episode(self):
        if not self.data:
            return None
        self.log('Returning next episode data', 2)
        return self.data.get('next_episode')

    def handle_addon_lookup_of_current_episode(self):
        if not self.data:
            return None
        self.log('Returning current episode data', 2)
        return self.data.get('current_episode')

    def _provider_int(self, key):
        value = self.data.get(key)
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            self.log('Ignoring invalid %s from provider', 1, key)
            return None

    def notification_time(self, total_time=None):
        # Alway use metadata, when available
        notification_time = self._provider_int('notification_time')
        if notification_time is not None:
            return max(0, notification_time)

        # Some consumers send the offset when the credits start (e.g. Netflix)
        notification_offset = self._provider_int('notification_offset')
        if total_time and notification_offset is not None:
            return total_time - notification_offset

        # Use a customized notification time, when configured
        # This is called every service tick, so the settings are cached per playback
        if total_time and get_setting_bool('customAutoPlayTime', cache=True):
            if total_time > 60 * 60:
                return get_setting_int('autoPlayTimeXL', cache=True)
            if total_time > 40 * 60:
                return get_setting_int('autoPlayTimeL', cache=True)
            if total_time > 20 * 60:
                return get_setting_int('autoPlayTimeM', cache=True)
            if total_time > 10 * 60:
                return get_setting_int('autoPlayTimeS', cache=True)
            return get_setting_int('autoPlayTimeXS', cache=True)

        # Use one global default, regardless of episode length
        return get_setting_int('autoPlaySeasonTime', cache=True)

    def notification_duration(self):
        """Return a provider-requested bounded popup duration, if any."""
        duration = self.data.get('notification_duration')
        if duration is None:
            return None
        try:
            duration = int(duration)
        except (TypeError, ValueError):
            self.log('Ignoring invalid notification duration', 1)
            return None
        if duration <= 0:
            return None
        # Keep a malformed provider payload from recreating a multi-minute
        # overlay. Native notifications do not send this field.
        return min(duration, 60)

    def get_now_playing(self, max_tries=20):
        """Return Player.GetItem details for the active player, or {} if none becomes active"""
        from_cache = Api._playerid_cache is not None
        playerid = Api._playerid_cache
        if playerid is None:
            # The player can take a moment to become active, so poll a bounded
            # number of times instead of busy-looping forever.
            monitor = self._get_monitor()
            result = {}
            for attempt in range(max_tries):
                result = jsonrpc(method='Player.GetActivePlayers') or {}
                self.log('Got active player', 2)
                players = result.get('result')
                if players:
                    playerid = players[0].get('playerid')
                    if playerid is not None:
                        Api._playerid_cache = playerid
                    break
                if attempt < max_tries - 1 and monitor.waitForAbort(0.1):
                    return {}

            if playerid is None:
                self.log('No active player found after %d tries', 1, max_tries)
                return {}

        # Get details of the playing media
        self.log('Getting details of now playing media', 2)
        result = jsonrpc(method='Player.GetItem', params={
            'playerid': playerid,
            'properties': ['episode', 'season', 'showtitle', 'tvshowid'],
        })
        if from_cache and (not isinstance(result, dict) or 'error' in result):
            Api._playerid_cache = None
            return self.get_now_playing(max_tries=max_tries)
        self.log('Got details of now playing media', 2)
        return result

    def handle_kodi_lookup_of_episode(self, tvshowid, current_file, include_watched, current_episode_id, current_season=None):
        season = None
        if current_season is not None:
            try:
                season_num = int(current_season)
            except (TypeError, ValueError):
                season_num = -1
            if season_num >= 0:
                season = season_num

        next_episode = None
        if season is not None:
            result = jsonrpc(method='VideoLibrary.GetEpisodes', params={
                'tvshowid': tvshowid,
                'season': season,
                'properties': ['file', 'playcount'],
                'sort': {'method': 'episode'},
            })
            if result.get('result'):
                next_episode = self.find_next_episode(
                    result, current_file, include_watched, current_episode_id
                )

        if next_episode is None:
            result = jsonrpc(method='VideoLibrary.GetEpisodes', params={
                'tvshowid': tvshowid,
                'properties': ['file', 'playcount'],
                'sort': {'method': 'episode'},
            })
            if not result.get('result'):
                return None
            next_episode = self.find_next_episode(
                result, current_file, include_watched, current_episode_id
            )

        if not next_episode:
            return None

        episode_id = next_episode.get('episodeid')
        if episode_id in (None, -1):
            return None

        details = jsonrpc(method='VideoLibrary.GetEpisodeDetails', params={
            'episodeid': episode_id,
            'properties': [
                'art', 'episode', 'firstaired', 'playcount', 'plot',
                'rating', 'runtime', 'season', 'showtitle', 'title',
            ],
        })
        episode_details = details.get('result', {}).get('episodedetails')
        if not episode_details:
            return None
        if isinstance(episode_details, dict) and 'episodeid' not in episode_details:
            episode_details['episodeid'] = episode_id

        self.log('Got details of next up episode', 2)
        return episode_details

    @staticmethod
    def showtitle_to_id(title):
        if not title:
            return -1
        result = jsonrpc(
            method='VideoLibrary.GetTVShows',
            id='libTvShows',
            params={
                'properties': ['title'],
                'filter': {'field': 'title', 'operator': 'is', 'value': title},
                'limits': {'start': 0, 'end': 1},
            },
        )

        for tvshow in result.get('result', {}).get('tvshows', []):
            if tvshow.get('label') == title or tvshow.get('title') == title:
                return tvshow.get('tvshowid', -1)
        return -1

    @staticmethod
    def get_episode_id(showid, show_season, show_episode):
        show_season = int(show_season)
        show_episode = int(show_episode)
        params = {
            'properties': ['episode', 'season'],
            'tvshowid': int(showid),
        }
        if show_season >= 0:
            params['season'] = show_season
        result = jsonrpc(method='VideoLibrary.GetEpisodes', params=params)

        for episode in result.get('result', {}).get('episodes', []):
            if episode.get('episodeid') and episode.get('season') == show_season and episode.get('episode') == show_episode:
                return episode.get('episodeid')

        return 0

    def find_next_episode(self, result, current_file, include_watched, current_episode_id):
        found_match = False
        current_library_file = current_file
        episodes = result.get('result', {}).get('episodes', [])
        for episode in episodes:
            # Find position of current episode
            episode_library_file = episode.get('file')
            if current_episode_id == episode.get('episodeid'):
                found_match = True
                current_library_file = episode_library_file
                continue
            # Check if it may be a multi-part episode
            if episode_library_file in (current_file, current_library_file):
                continue
            # Skip already watched episodes?
            if not include_watched and episode.get('playcount') > 0:
                continue
            if found_match:
                return episode

        # No next episode found
        self.log('No next episode found', 1)
        return None
