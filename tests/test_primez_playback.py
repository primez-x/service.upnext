# -*- coding: utf-8 -*-
# GNU General Public License v2.0 (see COPYING or https://www.gnu.org/licenses/gpl-2.0.txt)
"""Primez fork behaviour on top of upstream: watched-episode handoff, re-arming after a rewind,
the end of the file during the popup, add-on countdowns, repeat-one and the shared player"""

# pylint: disable=missing-docstring,protected-access,redefined-outer-name

import api
import monitor
import playbackmanager
import stillwatching
import upnext
from state import State
from test_credits_autoplay import run_credits  # noqa: F401 pylint: disable=unused-import
from test_file_handoff import run_ticks
from test_playbackmanager import Stub
from watchtimer import WatchTimer

CURRENT = 'current.mkv'


class RecordingApi(api.Api):
    def __init__(self, data=None, events=None, notification_time=30):  # pylint: disable=super-init-not-called
        self.data = dict(data or {})
        self.encoding = 'base64'
        self.events = [] if events is None else events
        self._notification_time = notification_time

    def notification_time(self, total_time=None):
        return self._notification_time

    def queue_next_item(self, episode):
        # Like Api: an add-on episode is only queued with a play_url
        if self.data and not self.data.get('play_url'):
            return False
        self.events.append('queue')
        return True

    def dequeue_next_item(self):
        self.events.append('dequeue')
        return False

    def reset_addon_data(self):
        self.events.append('reset-data')
        self.data = {}

    def play_addon_item(self):
        self.events.append('addon-next')

    def play_kodi_item(self, episode):
        self.events.append('kodi-next')


class Playback:
    """A playing file: play times are read one by one, the last one repeats"""

    def __init__(self, times, totals=(200,), events=None):
        self.times, self.totals = list(times), list(totals)
        self.events = [] if events is None else events
        self.ended = False
        self.reads = 0

    def getTime(self):  # pylint: disable=invalid-name
        self.reads += 1
        assert self.reads < 1000, 'The popup did not finish'
        return self.times.pop(0) if len(self.times) > 1 else self.times[0]

    def getTotalTime(self):  # pylint: disable=invalid-name
        return self.totals.pop(0) if len(self.totals) > 1 else self.totals[0]

    def getPlayingFile(self):  # pylint: disable=invalid-name
        if self.ended:
            raise RuntimeError('Kodi is not playing any media file')
        return CURRENT

    def isPlaying(self):  # pylint: disable=invalid-name
        return not self.ended

    def stop(self):
        self.events.append('stop')

    def playnext(self):
        self.events.append('playlist-next')


def popup_classes(pages):
    class NextPage(upnext.UpNext):
        def __init__(self, *args):  # pylint: disable=super-init-not-called
            self.cancel = self.dismissed = self.watchnow = self.auto_advance = False
            self.current_progress_percent = 100
            self.progress_step_size = 0
            self.properties = {}
            self.shown = self.closed = False
            pages.append(self)

        def show(self):
            self.shown = True

        def close(self):
            self.closed = True

        def getControl(self, control):  # pylint: disable=invalid-name
            return Stub(setPercent=lambda percent: None)

        def setProperty(self, key, value):  # pylint: disable=invalid-name
            self.properties[key] = value

    class StillPage(NextPage, stillwatching.StillWatching):
        pass

    return NextPage, StillPage


def make_manager(monkeypatch, playback, mode=0, data=None, episode=None, source='library'):
    """A PlaybackManager with a real popup loop, a recording Api and a scripted playback"""
    events = playback.events
    pages = []
    next_page, still_page = popup_classes(pages)
    settings = {'simpleMode': 1, 'playedInARow': 0, 'stillWatchingMinutes': 0, 'bedtimeHour': 0, 'bedtimeMinute': 0}
    monkeypatch.setattr(playbackmanager, 'get_setting_int', settings.get)
    monkeypatch.setattr(playbackmanager, 'get_setting_bool', lambda key, default=None: False)
    monkeypatch.setattr(api, 'get_setting_int', lambda key: 0)
    monkeypatch.setattr(api, 'binge_mode', lambda: False)
    monkeypatch.setattr(playbackmanager, 'addon_path', lambda: '')
    monkeypatch.setattr(playbackmanager, 'set_property', lambda key, value: None)
    monkeypatch.setattr(playbackmanager, 'clear_property', lambda key: None)
    monkeypatch.setattr(playbackmanager, 'event', lambda **kwargs: events.append('watched-signal'))
    monkeypatch.setattr(playbackmanager, 'getCondVisibility', lambda condition: False)
    monkeypatch.setattr(playbackmanager, 'playlist_position', lambda: 0)
    monkeypatch.setattr(playbackmanager, 'wait_for_abort', lambda seconds: False)
    monkeypatch.setattr(playbackmanager, 'UpNext', next_page)
    monkeypatch.setattr(playbackmanager, 'StillWatching', still_page)
    monkeypatch.setattr(State, '_shared_state', {})
    state = Stub(playing_next=False, queued=False, track=True, include_watched=True, current_episode_id=1,
                 play_mode=mode, played_in_a_row=1, pause=False, last_file=CURRENT, watch_timer=WatchTimer(),
                 popup_active=False, ended_during_popup=False)
    manager = playbackmanager.PlaybackManager.__new__(playbackmanager.PlaybackManager)
    manager.api = RecordingApi(data, events)
    manager.player = playback
    manager.state = state
    manager.demo = Stub(show=lambda: None, hide=lambda: None)
    episode = episode or {'episodeid': 2, 'playcount': 0}
    manager.play_item = Stub(get_next=lambda: (episode, source))
    manager._watch_limit_check_at = 0
    manager._popup_wake_pending = False
    manager._popup_play_mode = None
    manager._watched_checks = []
    manager._pending_resume = None
    manager._kodi_stopping = False
    manager._rearm = False
    manager.log = lambda *args, **kwargs: None
    return manager, pages


# Re-arm after a rewind or a growing stream

def test_rewind_out_of_the_notification_window_closes_the_popup_and_rearms(monkeypatch):
    playback = Playback([170, 171, 120])
    manager, pages = make_manager(monkeypatch, playback, data={'play_url': 'plugin://next'})

    assert manager.launch_up_next() is True  # keep tracking the file
    assert pages[0].shown and pages[0].closed
    assert manager.state.last_file is None  # the monitor shows Up Next again at the notification time
    assert playback.events == ['queue', 'dequeue']  # no stop, no play, no watched signal, add-on data kept
    assert manager.state.played_in_a_row == 1
    assert manager.api.data == {'play_url': 'plugin://next'}


def test_small_jumps_back_keep_the_popup_open(monkeypatch):
    playback = Playback([171, 168, 166, 199.5])
    manager, pages = make_manager(monkeypatch, playback)

    assert manager.launch_up_next() is False
    assert manager._rearm is False
    assert 'dequeue' not in playback.events
    assert manager.state.played_in_a_row == 2  # the countdown ended: the next episode plays


def test_growing_stream_closes_the_popup_and_rearms(monkeypatch):
    # The recording grows from 200 to 400 seconds while the popup is open
    playback = Playback([170, 171, 172], totals=[200, 200, 400])
    manager, _ = make_manager(monkeypatch, playback)

    assert manager.launch_up_next() is True
    assert manager.state.last_file is None


# The end of the file while the popup is open

def test_end_of_file_during_the_popup_still_plays_the_next_episode(monkeypatch):
    playback = Playback([170, 171])
    manager, _ = make_manager(monkeypatch, playback, data={'play_info': {'id': 2}}, source='addon')

    def ended():
        # Kodi ends the stream early and calls onPlayBackEnded while the popup is open
        if manager.state.popup_active:
            manager.state.ended_during_popup = True
            playback.ended = True
        return not playback.ended

    playback.isPlaying = ended

    assert manager.launch_up_next() is False
    assert playback.events == ['watched-signal', 'addon-next', 'reset-data']
    assert manager.state.ended_during_popup is False


def test_end_of_file_during_the_popup_resets_the_state_when_nothing_plays_next(monkeypatch):
    playback = Playback([170, 171])
    manager, _ = make_manager(monkeypatch, playback, mode=1, data={'play_url': 'plugin://next'})

    def ended():
        if manager.state.popup_active:
            manager.state.ended_during_popup = True
            playback.ended = True
        return not playback.ended

    playback.isPlaying = ended

    assert manager.launch_up_next() is False
    assert playback.events == ['queue', 'dequeue', 'reset-data']
    assert isinstance(manager.state, State)
    assert manager.state.track is False and manager.state.played_in_a_row == 1


# Watched next episodes start after the end of the file

def test_watched_next_episode_is_not_queued_and_starts_after_the_end(monkeypatch):
    playback = Playback([170, 199.5])
    manager, _ = make_manager(monkeypatch, playback, episode={'episodeid': 2, 'playcount': 1})
    states = iter([True, False])  # the popup loop, then the end of the file
    playback.isPlaying = lambda: next(states, False)

    assert manager.launch_up_next() is False
    assert playback.events == ['watched-signal', 'kodi-next', 'reset-data']
    assert manager.state.playing_next is True


def test_watched_queued_episode_is_dequeued_and_started_after_the_end(monkeypatch):
    playback = Playback([200])
    playback.ended = True
    manager, _ = make_manager(monkeypatch, playback, data={'play_url': 'plugin://next'})

    manager._play_next({'episodeid': 2}, 'addon', queued=True, advance_queued=False, watched=True)

    assert playback.events == ['dequeue', 'addon-next']
    assert manager.state.playing_next is True


def test_unwatched_queued_episode_keeps_kodis_end_of_file_autoplay(monkeypatch):
    playback = Playback([199.5])
    manager, _ = make_manager(monkeypatch, playback)

    manager._play_next({'episodeid': 2}, 'library', queued=True, advance_queued=False, watched=False)

    assert playback.events == []


def test_watch_now_advances_a_watched_episode_at_once(monkeypatch):
    playback = Playback([170])
    manager, _ = make_manager(monkeypatch, playback)

    manager._play_next({'episodeid': 2}, 'playlist', queued=False, advance_queued=True, watched=True)

    assert playback.events == ['playlist-next']


def test_watched_episode_waits_for_the_end_of_file_teardown(monkeypatch):
    # Kodi briefly reports no player while the ended file closes; a file opened in that moment can be closed
    playback = Playback([200])
    manager, _ = make_manager(monkeypatch, playback)
    playback.isPlaying = lambda: playback.events.append('isPlaying') or False
    monkeypatch.setattr(playbackmanager, 'wait_for_abort', lambda seconds: playback.events.append(seconds) or False)

    manager._play_next({'episodeid': 2}, 'library', queued=False, advance_queued=False, watched=True)

    assert playback.events == ['isPlaying', 0.25, 'isPlaying', 'kodi-next']


def test_watched_episode_yields_when_kodi_starts_the_next_file(monkeypatch):
    playback = Playback([200])
    manager, _ = make_manager(monkeypatch, playback)
    playing = iter([False, True])
    playback.isPlaying = lambda: next(playing)
    playback.getPlayingFile = iter([CURRENT, 'other.mkv']).__next__

    manager._play_next({'episodeid': 2}, 'library', queued=False, advance_queued=False, watched=True)

    assert playback.events == []


def test_watched_episode_is_not_started_when_playback_was_stopped(monkeypatch):
    playback = Playback([200])
    manager, _ = make_manager(monkeypatch, playback)

    def stopped(seconds):
        # onPlayBackStopped resets the state while the handoff waits
        manager.state.playing_next = False
        playback.ended = True
        return False

    monkeypatch.setattr(playbackmanager, 'wait_for_abort', stopped)

    manager._play_next({'episodeid': 2}, 'library', queued=False, advance_queued=False, watched=True)

    assert playback.events == []


def test_watched_episode_is_not_started_when_kodi_stops(monkeypatch):
    playback = Playback([200])
    manager, _ = make_manager(monkeypatch, playback)
    monkeypatch.setattr(playbackmanager, 'wait_for_abort', lambda seconds: True)

    manager._play_next({'episodeid': 2}, 'library', queued=False, advance_queued=False, watched=True)

    assert playback.events == []


# Countdowns set by an add-on (notification_duration)

def test_add_on_countdown_plays_the_next_episode_when_it_ends(monkeypatch, run_credits):  # noqa: F811
    monkeypatch.setattr(api.Api, 'notification_duration', lambda self: 10)
    events, state, clock, popup = run_credits(offset=None)

    assert events.count('addon-next') == 1
    assert 130 <= clock.time < 131  # 10 seconds of playback after the popup opened at 120
    assert popup.is_auto_advance()
    assert popup.shown_properties['credits_countdown'] == 'true'
    assert state.played_in_a_row == 2


def test_add_on_countdown_in_ask_mode_closes_the_popup_and_keeps_playing(monkeypatch, run_credits):  # noqa: F811
    monkeypatch.setattr(api.Api, 'notification_duration', lambda self: 10)
    events, _, clock, popup = run_credits(offset=None, mode=1)

    assert 130 <= clock.time < 131
    assert popup.is_dismissed()
    assert 'stop' not in events and 'addon-next' not in events
    assert popup.shown_properties.get('credits_countdown', '') == ''


def test_add_on_countdown_is_validated_and_capped():
    instance = object.__new__(api.Api)
    for value, expected in ((None, None), ('soon', None), (0, None), (-5, None), (10, 10), ('20', 20), (120, 60)):
        instance.data = {'notification_duration': value}
        assert instance.notification_duration() == expected


# Repeat one

def test_repeat_one_shows_no_popup_until_repeat_is_turned_off(monkeypatch):
    repeat = {'one': True}
    monkeypatch.setattr(monitor, 'is_repeat_one', lambda: repeat['one'])

    def repeat_off(_instance):
        repeat['one'] = False

    instance = run_ticks(monkeypatch, [
        ('episode.mkv', 1800.0, 1700.0),
        ('episode.mkv', 1800.0, 1760.0),  # in the notification window, but Kodi repeats the episode
        ('episode.mkv', 1800.0, 1770.0),
        ('episode.mkv', 1800.0, 1780.0),
    ], library=True, events={3: repeat_off})

    assert instance.popups == [('episode.mkv', 1780.0)]


# One player for the service

def test_service_uses_a_single_player_instance(monkeypatch):
    import player as player_module
    import playitem

    for shared in (api.Api, State, playbackmanager.PlaybackManager, playitem.PlayItem):
        monkeypatch.setattr(shared, '_shared_state', {})
    instances = []

    def counting_player():
        instances.append(player_module.UpNextPlayer())
        return instances[-1]

    for module in (monitor, playbackmanager, playitem):
        monkeypatch.setattr(module, 'UpNextPlayer', counting_player)

    service = monitor.UpNextMonitor()

    assert instances == [service.player]
    assert service.playback_manager.player is service.player
    assert service.playback_manager.play_item.player is service.player
