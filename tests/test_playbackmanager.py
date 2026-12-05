# -*- coding: utf-8 -*-
# GNU General Public License v2.0 (see COPYING or https://www.gnu.org/licenses/gpl-2.0.txt)

from __future__ import absolute_import, division, unicode_literals

import pytest
import playbackmanager
from api import Api
from playbackmanager import PlaybackManager


class RecordingPlayer:
    def __init__(self):
        self.playnext_calls = 0
        self.playing = False

    def playnext(self):
        self.playnext_calls += 1

    def isPlaying(self):
        return self.playing

    def getPlayingFile(self):
        return 'current.mkv'


class RecordingApi:
    def __init__(self, has_addon_data=False, notification_duration=None,
                 notification_time=120):
        self._has_addon_data = has_addon_data
        self._notification_duration = notification_duration
        self._notification_time = notification_time
        self.addon_items_played = 0
        self.dequeue_calls = 0
        self.kodi_items_played = []
        self.queue_calls = 0

    def has_addon_data(self):
        return self._has_addon_data

    def play_addon_item(self):
        self.addon_items_played += 1

    def dequeue_next_item(self):
        self.dequeue_calls += 1
        return False

    def queue_next_item(self, episode):
        self.queue_calls += 1
        return True

    def play_kodi_item(self, episode):
        self.kodi_items_played.append(episode)

    def notification_duration(self):
        return self._notification_duration

    def notification_time(self, total_time=None):
        return self._notification_time


class FastMonitor:
    @staticmethod
    def abortRequested():
        return False

    @staticmethod
    def waitForAbort(timeout=None):
        return False


def manager_with_recorders(has_addon_data=False, notification_duration=None,
                           notification_time=120):
    manager = PlaybackManager.__new__(PlaybackManager)
    manager.monitor = FastMonitor()
    manager.player = RecordingPlayer()
    manager.demo = type('Demo', (), {
        'show': lambda self: None, 'hide': lambda self: None,
    })()
    manager.api = RecordingApi(
        has_addon_data=has_addon_data,
        notification_duration=notification_duration,
        notification_time=notification_time,
    )
    manager.state = type('RecordingState', (object,), {
        'playing_next': False,
        'queued': True,
        'played_in_a_row': 1,
    })()
    return manager


def test_watched_queued_episode_starts_directly_after_end_of_stream():
    manager = manager_with_recorders(has_addon_data=True)

    manager._play_episode(
        {'episodeid': 2},
        source=None,
        queued=True,
        explicit_advance=False,
        watched_episode=True,
    )

    assert manager.player.playnext_calls == 0
    assert manager.api.addon_items_played == 1
    assert manager.api.dequeue_calls == 1
    assert manager.api.kodi_items_played == []
    assert manager.state.playing_next is True
    assert manager.state.queued is False


def test_unwatched_queued_episode_keeps_kodi_end_of_stream_autoplay():
    manager = manager_with_recorders()

    manager._play_episode(
        {'episodeid': 2},
        source=None,
        queued=True,
        explicit_advance=False,
        watched_episode=False,
    )

    assert manager.player.playnext_calls == 0


def test_existing_playlist_explicitly_advances_when_requested():
    manager = manager_with_recorders()

    manager._play_episode(
        {'episodeid': 2},
        source='playlist',
        queued=False,
        explicit_advance=True,
        watched_episode=False,
    )

    assert manager.player.playnext_calls == 1


def test_provider_countdown_expiry_advances_queued_watched_episode():
    manager = manager_with_recorders(has_addon_data=True)

    manager._play_episode(
        {'episodeid': 2},
        source=None,
        queued=True,
        explicit_advance=True,
        watched_episode=True,
    )

    assert manager.player.playnext_calls == 1
    assert manager.api.addon_items_played == 0


def test_launch_popup_treats_provider_countdown_expiry_as_explicit_advance(
        monkeypatch):
    monkeypatch.setattr(playbackmanager, 'get_setting_int',
                        lambda setting, **_kwargs: 0 if setting == 'playedInARow' else 1)
    monkeypatch.setattr(playbackmanager, 'UpNext',
                        lambda *args, **kwargs: RecordingPage())
    monkeypatch.setattr(playbackmanager, 'StillWatching',
                        lambda *args, **kwargs: RecordingPage())
    monkeypatch.setattr(playbackmanager, 'event',
                        lambda *args, **kwargs: None)
    manager = manager_with_recorders(has_addon_data=True)
    manager.state.include_watched = True
    manager.state.current_episode_id = 1
    manager.state.track = True
    manager.state.play_mode = 0
    manager.show_popup_and_wait = (
        lambda episode, next_page, still_page, queue_next=False: (True, False, True, False)
    )
    manager.extract_play_info = (
        lambda next_page, showing_next, showing_still, still_page:
        (True, False)
    )
    captured = {}

    def record_play(episode, source, queued, explicit_advance,
                    watched_episode):
        captured.update(
            explicit_advance=explicit_advance,
            watched_episode=watched_episode,
            queued=queued,
        )

    manager._play_episode = record_play

    assert manager.launch_popup({
        'episodeid': 2,
        'playcount': 1,
    }) == (True, True)
    assert captured == {
        'explicit_advance': True,
        'watched_episode': True,
        'queued': False,
    }


def test_addon_episode_uses_addon_playback_when_not_queued():
    manager = manager_with_recorders(has_addon_data=True)

    manager._play_episode(
        {'episodeid': 2},
        source=None,
        queued=False,
        explicit_advance=False,
        watched_episode=False,
    )

    assert manager.player.playnext_calls == 0
    assert manager.api.addon_items_played == 1


def test_local_episode_uses_kodi_playback_when_not_queued():
    manager = manager_with_recorders()
    episode = {'episodeid': 2}

    manager._play_episode(
        episode,
        source=None,
        queued=False,
        explicit_advance=False,
        watched_episode=False,
    )

    assert manager.player.playnext_calls == 0
    assert manager.api.kodi_items_played == [episode]


class TimedPlayer:
    def __init__(self, times, total_time=200):
        self.times = list(times)
        self.last_time = self.times[-1]
        self.total_time = total_time

    def getTime(self):
        if self.times:
            self.last_time = self.times.pop(0)
        return self.last_time

    def getTotalTime(self):
        return self.total_time

    def isPlaying(self):
        return True


class RecordingPage:
    def __init__(self):
        self.shown = False
        self.closed = False
        self.progress_step_size = None
        self.remaining_updates = []

    def set_item(self, episode):
        self.episode = episode

    def set_progress_step_size(self, progress_step_size):
        self.progress_step_size = progress_step_size

    def show(self):
        self.shown = True

    def close(self):
        self.closed = True

    def is_cancel(self):
        return False

    def is_watch_now(self):
        return False

    def is_still_watching(self):
        return False

    def update_progress_control(self, remaining=None, runtime=None, period=None):
        self.remaining_updates.append(remaining)


def test_provider_countdown_starts_at_popup_and_expires_after_ten_playback_seconds(
        monkeypatch):
    monkeypatch.setattr(playbackmanager, 'get_setting_int', lambda setting, **_kwargs: 0)
    monkeypatch.setattr(playbackmanager, 'set_property',
                        lambda key, value: None)
    manager = manager_with_recorders(notification_duration=10)
    manager.player = TimedPlayer([100, 100, 102, 109, 110])
    manager.state.played_in_a_row = 1
    manager.state.pause = False
    next_up_page = RecordingPage()
    still_watching_page = RecordingPage()

    result = manager.show_popup_and_wait(
        {'runtime': 1200},
        next_up_page,
        still_watching_page,
    )

    assert result == (True, False, True, False)
    assert next_up_page.shown is True
    assert still_watching_page.shown is False
    assert next_up_page.remaining_updates == [10, 8, 1]
    assert next_up_page.progress_step_size == 1


def test_provider_notification_duration_is_validated_and_capped():
    api = Api()
    cases = (
        (None, None),
        ('invalid', None),
        (0, None),
        (10, 10),
        (120, 60),
    )

    for configured, expected in cases:
        api.data = {'notification_duration': configured}
        assert api.notification_duration() == expected


def test_watched_episode_handoff_bails_out_when_playback_was_stopped(
        monkeypatch):
    manager = manager_with_recorders(has_addon_data=True)
    manager.player.playing = True

    def stopped_while_waiting(timeout):
        # onPlayBackStopped/onPlayBackError reset the shared State
        manager.state.playing_next = False
        manager.player.playing = False
        return False

    monkeypatch.setattr(manager, '_wait_for_abort', stopped_while_waiting)

    manager._play_episode(
        {'episodeid': 2},
        source=None,
        queued=True,
        explicit_advance=False,
        watched_episode=True,
    )

    assert manager.api.addon_items_played == 0
    assert manager.api.kodi_items_played == []


def test_watched_library_episode_waits_for_end_of_stream_teardown(monkeypatch):
    # Kodi briefly reports no player while the ended stream tears down; a
    # new playback opened in that moment can be closed by the teardown
    manager = manager_with_recorders()
    events = []
    manager.player.isPlaying = lambda: events.append('isPlaying') or False
    monkeypatch.setattr(manager, '_wait_for_abort', lambda timeout: events.append(timeout) or False)
    manager.api.play_kodi_item = lambda episode: events.append('play')

    manager._play_episode(
        {'episodeid': 2, 'playcount': 1},
        source=None,
        queued=False,
        explicit_advance=False,
        watched_episode=True,
    )

    assert events == ['isPlaying', 0.25, 'isPlaying', 'play']


def test_watched_library_episode_yields_to_playback_started_during_teardown(monkeypatch):
    manager = manager_with_recorders()
    playing = iter([False, True, True])
    manager.player.isPlaying = lambda: next(playing)
    manager.player.getPlayingFile = iter(['current.mkv', 'other.mkv']).__next__
    monkeypatch.setattr(manager, '_wait_for_abort', lambda timeout: False)

    manager._play_episode(
        {'episodeid': 2, 'playcount': 1},
        source=None,
        queued=False,
        explicit_advance=False,
        watched_episode=True,
    )

    assert manager.api.kodi_items_played == []


def test_watched_episode_handoff_bails_out_on_abort(monkeypatch):
    manager = manager_with_recorders(has_addon_data=True)
    manager.player.playing = True
    monkeypatch.setattr(manager, '_wait_for_abort', lambda timeout: True)

    manager._play_episode(
        {'episodeid': 2},
        source=None,
        queued=True,
        explicit_advance=False,
        watched_episode=True,
    )

    assert manager.api.addon_items_played == 0
    assert manager.api.kodi_items_played == []


def test_get_now_playing_gives_up_when_no_player_becomes_active(monkeypatch):
    import api as api_module
    Api._shared_state.clear()
    Api.clear_caches()
    calls = []

    def no_active_player(**kwargs):
        calls.append(kwargs.get('method'))
        return {'result': []}

    class NoAbortMonitor:
        def waitForAbort(self, timeout):
            return False

    monkeypatch.setattr(api_module, 'jsonrpc', no_active_player)
    monkeypatch.setattr(api_module, 'Monitor', NoAbortMonitor)

    assert Api().get_now_playing() == {}
    assert calls == ['Player.GetActivePlayers'] * 20


def test_get_now_playing_stops_polling_on_abort(monkeypatch):
    import api as api_module
    Api._shared_state.clear()
    Api.clear_caches()
    calls = []

    def no_active_player(**kwargs):
        calls.append(kwargs.get('method'))
        return {'result': []}

    class AbortMonitor:
        def waitForAbort(self, timeout):
            return True

    monkeypatch.setattr(api_module, 'jsonrpc', no_active_player)
    monkeypatch.setattr(api_module, 'Monitor', AbortMonitor)

    assert Api().get_now_playing() == {}
    assert calls == ['Player.GetActivePlayers']


def test_get_next_bails_out_when_now_playing_is_unknown():
    from playitem import PlayItem

    play_item = PlayItem.__new__(PlayItem)
    play_item.state = type('RecordingState', (object,), {})()
    play_item.player = type('P', (object,), {'get_last_file': lambda self: 'a.mkv'})()
    lookups = []
    play_item.api = type('A', (object,), {
        'has_addon_data': lambda self: None,
        'get_now_playing': lambda self: {},
        'handle_kodi_lookup_of_episode': lambda self, *args: lookups.append(args),
    })()
    play_item.get_playlist_position = lambda: False

    assert play_item.get_next() == (None, None)
    assert lookups == []


def test_get_next_tolerates_missing_addon_current_episode():
    from playitem import PlayItem

    play_item = PlayItem.__new__(PlayItem)
    play_item.state = type('RecordingState', (object,), {
        'current_tv_show_id': None,
    })()
    play_item.api = type('A', (object,), {
        'has_addon_data': lambda self: True,
        'handle_addon_lookup_of_next_episode': lambda self: {'episodeid': 2},
        'handle_addon_lookup_of_current_episode': lambda self: None,
    })()
    play_item.get_playlist_position = lambda: False

    assert play_item.get_next() == ({'episodeid': 2}, 'addon')
    assert play_item.state.current_episode_id is None


def test_monitor_survives_unexpected_launch_errors(monkeypatch):
    import monitor as monitor_module

    service = monitor_module.UpNextMonitor.__new__(monitor_module.UpNextMonitor)
    events = []
    ticks = iter([False, False, True])

    service.player = type('P', (object,), {
        'check_video_due': lambda self: None,
        'disable_tracking': lambda self: events.append('disable'),
        'reset_queue': lambda self: events.append('reset_queue'),
    })()
    service.api = type('A', (object,), {
        'reset_addon_data': lambda self: events.append('reset_data'),
    })()
    service.playback_manager = type('M', (object,), {
        'close_popup': lambda self: events.append('close_popup'),
    })()
    service.playback_manager.demo = type('D', (object,), {
        'hide': lambda self: events.append('hide'),
    })()

    def boom():
        events.append('check')
        raise ValueError('boom')

    monkeypatch.setattr(service, 'abortRequested', lambda: False, raising=False)
    monkeypatch.setattr(service, 'waitForAbort', lambda timeout: next(ticks), raising=False)
    monkeypatch.setattr(service, '_check_playback', boom, raising=False)

    service.run()

    assert events.count('check') == 2
    assert events.count('disable') == 2
    assert events.count('close_popup') == 2
    assert events.count('reset_data') == 2


class SeekablePlayer(TimedPlayer):
    def __init__(self, times, total_time=200):
        TimedPlayer.__init__(self, times, total_time=total_time)
        self.stop_calls = 0

    def stop(self):
        self.stop_calls += 1


def test_seeking_back_out_of_notification_window_closes_popup(monkeypatch):
    properties = {'service.upnext.dialog': None}
    monkeypatch.setattr(playbackmanager, 'get_setting_int', lambda setting, **_kwargs: 0)
    monkeypatch.setattr(playbackmanager, 'set_property',
                        lambda key, value: properties.update({key: value}))
    monkeypatch.setattr(playbackmanager, 'clear_property',
                        lambda key: properties.update({key: None}))
    manager = manager_with_recorders(notification_time=30)
    # Popup shown 30s before the end, the user rewinds 50s after one second
    manager.player = TimedPlayer([170, 171, 121, 121])
    manager.state.played_in_a_row = 1
    manager.state.pause = False
    next_up_page = RecordingPage()
    still_watching_page = RecordingPage()

    result = manager.show_popup_and_wait(
        {'runtime': 1200},
        next_up_page,
        still_watching_page,
    )

    assert result == (False, False, False, True)
    assert next_up_page.shown is True
    assert next_up_page.closed is True
    assert next_up_page.remaining_updates == [29]
    assert properties['service.upnext.dialog'] is None


class GrowingPlayer(TimedPlayer):
    """A stream whose duration grows while it plays (catch-up, recording)"""
    def __init__(self, times, totals):
        TimedPlayer.__init__(self, times)
        self.totals = list(totals)

    def getTotalTime(self):
        if len(self.totals) > 1:
            return self.totals.pop(0)
        return self.totals[0]


def test_popup_closes_when_stream_duration_grows(monkeypatch):
    monkeypatch.setattr(playbackmanager, 'get_setting_int', lambda setting, **_kwargs: 0)
    monkeypatch.setattr(playbackmanager, 'set_property', lambda key, value: None)
    monkeypatch.setattr(playbackmanager, 'clear_property', lambda key: None)
    manager = manager_with_recorders(notification_time=30)
    # Popup shown 30s before the reported end; the recording then grows to 400s
    manager.player = GrowingPlayer([170, 171, 172, 200], [200, 200, 400])
    manager.state.played_in_a_row = 1
    manager.state.pause = False
    next_up_page = RecordingPage()

    result = manager.show_popup_and_wait({}, next_up_page, None)

    assert result == (False, False, False, True)
    assert next_up_page.closed is True


def test_small_position_jitter_keeps_popup_open(monkeypatch):
    monkeypatch.setattr(playbackmanager, 'get_setting_int', lambda setting, **_kwargs: 0)
    monkeypatch.setattr(playbackmanager, 'set_property', lambda key, value: None)
    manager = manager_with_recorders(notification_time=30)
    # Popup shown slightly late, small backwards jumps stay within the grace
    manager.player = TimedPlayer([171, 168, 166, 199.5])
    manager.state.played_in_a_row = 1
    manager.state.pause = False
    next_up_page = RecordingPage()

    result = manager.show_popup_and_wait({}, next_up_page, RecordingPage())

    assert result == (True, False, False, False)
    assert next_up_page.closed is False


def test_seek_back_rearms_up_next_without_advancing(monkeypatch):
    monkeypatch.setattr(playbackmanager, 'get_setting_int',
                        lambda setting, **_kwargs: 0 if setting in ('autoPlayMode', 'playedInARow') else 1)
    monkeypatch.setattr(playbackmanager, 'get_setting_bool', lambda setting, **_kwargs: False)
    monkeypatch.setattr(playbackmanager, 'UpNext',
                        lambda *args, **kwargs: RecordingPage())
    monkeypatch.setattr(playbackmanager, 'StillWatching',
                        lambda *args, **kwargs: RecordingPage())
    events = []
    monkeypatch.setattr(playbackmanager, 'event',
                        lambda *args, **kwargs: events.append(kwargs))
    manager = manager_with_recorders()
    manager.player = SeekablePlayer([170])
    manager.api.reset_addon_data = lambda: events.append('reset_addon_data')
    manager.play_item = type('PI', (object,), {
        'get_next': lambda self: ({'episodeid': 2, 'playcount': 0}, 'library'),
    })()
    manager.state.queued = False
    manager.state.current_episode_id = 1
    manager.state.track = True
    manager.state.last_file = 'current.mkv'

    def show_and_seek_back(episode, next_page, still_page, queue_next=False):
        if queue_next:
            manager.state.queued = manager.api.queue_next_item(episode)
        return (False, False, False, True)

    manager.show_popup_and_wait = show_and_seek_back
    manager.extract_play_info = None  # Must not be called

    assert manager.launch_up_next() is True
    assert manager.rearm is True
    # Queued next episode is removed again, queued again when shown next time
    assert manager.api.queue_calls == 1
    assert manager.api.dequeue_calls == 1
    assert manager.state.queued is False
    assert manager.state.last_file is None
    assert manager.state.playing_next is False
    assert manager.player.stop_calls == 0
    # Add-on data is kept, nothing is played and no watched signal is sent
    assert events == []


def _manager_for_launch(monkeypatch, popup_result, on_popup=None, play_mode=1):
    monkeypatch.setattr(
        playbackmanager, 'get_setting_int',
        lambda setting, **_kwargs: (
            play_mode if setting == 'autoPlayMode'
            else (0 if setting == 'playedInARow' else 1)
        ),
    )
    monkeypatch.setattr(playbackmanager, 'get_setting_bool', lambda setting, **_kwargs: False)
    monkeypatch.setattr(playbackmanager, 'UpNext', lambda *args, **kwargs: RecordingPage())
    monkeypatch.setattr(playbackmanager, 'StillWatching', lambda *args, **kwargs: RecordingPage())
    monkeypatch.setattr(playbackmanager, 'event', lambda *args, **kwargs: None)
    monkeypatch.setattr(playbackmanager, 'set_property', lambda key, value: None)
    monkeypatch.setattr(playbackmanager, 'clear_property', lambda key: None)

    class ResettableState(object):
        def __init__(self):
            self.resets = 0

        def reset(self):
            self.resets += 1

    manager = manager_with_recorders()
    manager.player = SeekablePlayer([170])
    manager.api.reset_addon_data = lambda: None
    manager.play_item = type('PI', (object,), {
        'get_next': lambda self: ({'episodeid': 2, 'playcount': 0}, 'library'),
    })()
    manager.state = ResettableState()
    manager.state.queued = False
    manager.state.playing_next = False
    manager.state.current_episode_id = 1
    manager.state.track = True
    manager.state.pause = False
    manager.state.played_in_a_row = 1

    def show(episode, next_page, still_page, queue_next=False):
        assert manager.state.popup_active is True
        if queue_next:
            manager.state.queued = manager.api.queue_next_item(episode)
        if on_popup:
            on_popup(manager)
        return popup_result

    manager.show_popup_and_wait = show
    return manager


def test_end_of_file_during_popup_resets_state_when_nothing_plays_next(monkeypatch):
    def ended(manager):
        manager.state.ended_during_popup = True

    manager = _manager_for_launch(monkeypatch, (True, False, False, False), ended)

    assert manager.launch_up_next() is False
    assert manager.state.popup_active is False
    assert manager.state.resets == 1


def test_abort_during_popup_plays_nothing(monkeypatch):
    class AbortingMonitor(object):
        def abortRequested(self):
            return True

    manager = _manager_for_launch(monkeypatch, (True, False, False, False), play_mode=0)
    manager.monitor = AbortingMonitor()

    assert manager.launch_up_next() is False
    assert manager.state.playing_next is False
    assert manager.api.dequeue_calls == 1
    assert manager.player.stop_calls == 0


def test_monitor_keeps_tracking_when_up_next_rearms(monkeypatch):
    import monitor as monitor_module

    monkeypatch.setattr(monitor_module, 'get_property', lambda key: '')
    service = monitor_module.UpNextMonitor.__new__(monitor_module.UpNextMonitor)
    calls = []
    service.player = type('P', (object,), {
        'is_tracking': lambda self: True,
        'isExternalPlayer': lambda self: False,
        'get_last_file': lambda self: None,
        'set_last_file': lambda self, filename: calls.append(('last_file', filename)),
        'getPlayingFile': lambda self: 'current.mkv',
        'getTotalTime': lambda self: 200,
        'getTime': lambda self: 175,
        'disable_tracking': lambda self: calls.append('disable'),
    })()
    service.api = type('A', (object,), {
        'notification_time': lambda self, total_time=None: 30,
    })()
    service.playback_manager = type('M', (object,), {
        'launch_up_next': lambda self: calls.append('launch') or True,
        'handle_demo': lambda self, current_file, total_time: None,
    })()

    service._check_playback()

    assert calls == [('last_file', 'current.mkv'), 'launch']


def test_monitor_follows_growing_stream_duration(monkeypatch):
    import monitor as monitor_module

    monkeypatch.setattr(monitor_module, 'get_property', lambda key: '')
    monkeypatch.setattr(monitor_module, 'get_setting_bool', lambda *args, **kwargs: False)
    monkeypatch.setattr(monitor_module, 'is_repeat_one', lambda: False)
    service = monitor_module.UpNextMonitor.__new__(monitor_module.UpNextMonitor)
    service.clear_playback_cache()
    playback = {'time': 0, 'total': 600}
    calls = []
    service.player = type('P', (object,), {
        'is_tracking': lambda self: True,
        'isExternalPlayer': lambda self: False,
        'get_last_file': lambda self: None,
        'set_last_file': lambda self, filename: None,
        'getPlayingFile': lambda self: 'plugin://live/episode',
        'getTotalTime': lambda self: playback['total'],
        'getTime': lambda self: playback['time'],
        'disable_tracking': lambda self: calls.append('disable'),
    })()
    service.api = type('A', (object,), {
        'notification_time': lambda self, total_time=None: 60,
    })()
    service.playback_manager = type('M', (object,), {
        'launch_up_next': lambda self: calls.append('launch') or True,
        'handle_demo': lambda self, current_file, total_time: None,
    })()

    service._check_playback()
    # The in-progress recording grows from 600s to 1800s
    playback['total'] = 1800
    for play_time in range(100, 700, 2):
        playback['time'] = play_time
        service._check_playback()

    assert calls == []


def test_launch_up_next_reads_play_settings_fresh(monkeypatch):
    settings = {'autoPlayMode': 1, 'includeWatched': True, 'enablePlaylist': False}
    monkeypatch.setattr(playbackmanager, 'get_setting_int', lambda setting, **_kwargs: settings[setting])
    monkeypatch.setattr(playbackmanager, 'get_setting_bool', lambda setting, **_kwargs: settings[setting])
    manager = manager_with_recorders()
    manager.state.play_mode = 0
    manager.state.include_watched = False
    manager.play_item = type('PI', (object,), {
        'get_next': lambda self: (None, None),
    })()

    assert manager.launch_up_next() is False
    assert manager.state.play_mode == 1
    assert manager.state.include_watched is True


def test_launch_up_next_does_not_restore_a_cancelled_handoff(monkeypatch):
    monkeypatch.setattr(playbackmanager, 'get_setting_int', lambda setting, **_kwargs: 0)
    monkeypatch.setattr(playbackmanager, 'get_setting_bool', lambda setting, **_kwargs: False)
    manager = manager_with_recorders()
    manager.api.reset_addon_data = lambda: None
    manager.play_item = type('PI', (object,), {
        'get_next': lambda self: ({'episodeid': 2}, 'library'),
    })()

    def stopped_during_handoff(episode, source):
        # onPlayBackStopped reset the shared State while waiting for the handoff
        manager.state.playing_next = False
        manager.state.queued = False
        return True, True

    manager.launch_popup = stopped_during_handoff

    assert manager.launch_up_next() is False
    assert manager.state.playing_next is False


def test_popup_is_closed_when_waiting_fails(monkeypatch):
    properties = {}
    monkeypatch.setattr(playbackmanager, 'get_setting_int', lambda setting, **_kwargs: 0)
    monkeypatch.setattr(playbackmanager, 'set_property',
                        lambda key, value: properties.update({key: value}))
    monkeypatch.setattr(playbackmanager, 'clear_property',
                        lambda key: properties.update({key: None}))
    manager = manager_with_recorders()
    manager.player = TimedPlayer([170, 171])
    manager.state.played_in_a_row = 1
    manager.state.pause = False
    next_up_page = RecordingPage()

    def broken_update(remaining=None, runtime=None, period=None):
        raise ValueError('skin error')

    next_up_page.update_progress_control = broken_update

    try:
        manager.show_popup_and_wait({}, next_up_page, RecordingPage())
    except ValueError:
        pass
    else:
        raise AssertionError('ValueError was not raised')

    assert next_up_page.closed is True
    assert manager.open_pages == ()
    assert properties['service.upnext.dialog'] is None

    # Service error recovery closing the popup again is harmless
    next_up_page.closed = False
    manager.close_popup()
    assert next_up_page.closed is False


def test_service_error_recovery_closes_open_popup(monkeypatch):
    properties = {}
    monkeypatch.setattr(playbackmanager, 'clear_property',
                        lambda key: properties.update({key: None}))
    manager = manager_with_recorders()
    page = RecordingPage()
    manager.open_pages = (page,)

    manager.close_popup()

    assert page.closed is True
    assert manager.open_pages == ()
    assert properties['service.upnext.dialog'] is None


def test_service_uses_a_single_player_instance(monkeypatch):
    import monitor as monitor_module
    import player as player_module

    instances = []
    player_init = player_module.UpNextPlayer.__init__

    def counting_init(self, monitor=None):
        instances.append(self)
        player_init(self, monitor=monitor)

    monkeypatch.setattr(player_module.UpNextPlayer, '__init__', counting_init)

    service = monitor_module.UpNextMonitor()

    assert len(instances) == 1
    assert service.player is instances[0]
    assert service.player.monitor is service
    assert service.playback_manager.player is service.player
    assert service.playback_manager.play_item.player is service.player


def _repeat_conditions(mode):
    """Kodi's playlist repeat conditions for repeat mode off, all or one"""
    return {
        'Playlist.IsRepeat': mode == 'all',
        'Playlist.IsRepeatOne': mode == 'one',
    }


def _check_playback_with_repeat(monkeypatch, mode):
    import monitor as monitor_module
    import utils

    conditions = _repeat_conditions(mode)
    monkeypatch.setattr(utils, 'getCondVisibility', lambda condition: conditions.get(condition, False),
                        raising=False)
    monkeypatch.setattr(monitor_module, 'get_property', lambda key: '')
    shown = []
    manager = _manager_for_launch(monkeypatch, (True, False, False, False),
                                  lambda manager: shown.append(True), play_mode=0)
    service = monitor_module.UpNextMonitor.__new__(monitor_module.UpNextMonitor)
    calls = []
    service.player = type('P', (object,), {
        'is_tracking': lambda self: True,
        'isExternalPlayer': lambda self: False,
        'get_last_file': lambda self: None,
        'set_last_file': lambda self, filename: calls.append(('last_file', filename)),
        'getPlayingFile': lambda self: 'current.mkv',
        'getTotalTime': lambda self: 200,
        'getTime': lambda self: 175,
        'disable_tracking': lambda self: calls.append('disable'),
    })()
    service.api = type('A', (object,), {
        'notification_time': lambda self, total_time=None: 30,
    })()
    service.playback_manager = manager

    service._check_playback()
    return manager, shown, calls


def test_repeat_one_shows_no_popup_and_queues_nothing(monkeypatch):
    manager, shown, calls = _check_playback_with_repeat(monkeypatch, 'one')

    assert shown == []
    assert manager.api.queue_calls == 0
    assert manager.state.queued is False
    # Keep tracking without marking the file processed: turning repeat off
    # before the end still shows Up Next
    assert calls == []


def test_repeat_off_and_all_show_the_popup(monkeypatch):
    for mode in ('off', 'all'):
        manager, shown, calls = _check_playback_with_repeat(monkeypatch, mode)

        assert shown == [True], mode
        assert manager.api.queue_calls == 1, mode
        assert calls[0] == ('last_file', 'current.mkv'), mode


class PausedPopupMonitor(object):
    def __init__(self, abort_after=None):
        self.abort_after = abort_after
        self.timeouts = []

    def abortRequested(self):
        return (self.abort_after is not None
                and len(self.timeouts) >= self.abort_after)

    def waitForAbort(self, timeout=None):
        self.timeouts.append(timeout)
        return self.abortRequested()


class CancellingPage(RecordingPage):
    def __init__(self, cancel_after):
        RecordingPage.__init__(self)
        self.cancel_after = cancel_after
        self.checks = 0

    def is_cancel(self):
        self.checks += 1
        return self.checks > self.cancel_after


def _paused_popup_manager(monkeypatch, monitor):
    monkeypatch.setattr(playbackmanager, 'get_setting_int', lambda setting, **_kwargs: 0)
    monkeypatch.setattr(playbackmanager, 'set_property', lambda key, value: None)
    manager = manager_with_recorders(notification_time=30)
    manager.monitor = monitor
    manager.player = TimedPlayer([171])
    manager.state.played_in_a_row = 1
    manager.state.pause = True
    return manager


def test_paused_popup_polls_slowly_and_exits_when_closed(monkeypatch):
    monitor = PausedPopupMonitor()
    manager = _paused_popup_manager(monkeypatch, monitor)
    next_up_page = CancellingPage(cancel_after=3)

    result = manager.show_popup_and_wait({}, next_up_page, RecordingPage())

    assert result == (True, False, False, False)
    assert monitor.timeouts == [0.1, 0.1, 0.1]
    assert next_up_page.remaining_updates == []


def test_paused_popup_exits_on_abort(monkeypatch):
    monitor = PausedPopupMonitor(abort_after=2)
    manager = _paused_popup_manager(monkeypatch, monitor)

    result = manager.show_popup_and_wait({}, RecordingPage(), RecordingPage())

    assert result == (True, False, False, False)
    assert monitor.timeouts == [0.1, 0.1]


def test_playing_popup_keeps_fast_polling(monkeypatch):
    monitor = PausedPopupMonitor()
    manager = _paused_popup_manager(monkeypatch, monitor)
    manager.state.pause = False
    manager.player = TimedPlayer([171, 172, 199.5])

    manager.show_popup_and_wait({}, RecordingPage(), RecordingPage())

    assert monitor.timeouts == [0.1, 0.1]


@pytest.mark.parametrize('mode,cancel,watch_now,still_confirm,show_still,expired,track,expected_count,plays', [
    (0, True, False, False, False, False, True, 2, False),
    (1, False, False, False, False, True, True, 2, False),
    (1, False, False, False, False, False, True, 2, False),
    (0, False, False, False, False, False, False, 2, False),
    (0, False, False, False, False, False, True, 3, True),
    (1, False, True, False, False, False, True, 1, True),
    (0, False, False, True, True, False, True, 1, True),
    (1, False, False, True, True, False, True, 1, True),
    (0, True, False, False, True, False, True, 2, False),
])
def test_binge_count_changes_only_for_next_episode_path(
        monkeypatch, mode, cancel, watch_now, still_confirm, show_still, expired,
        track, expected_count, plays):
    next_page, still_page = RecordingPage(), RecordingPage()
    next_page.is_cancel = lambda: cancel
    next_page.is_watch_now = lambda: watch_now
    still_page.is_cancel = lambda: cancel
    still_page.is_still_watching = lambda: still_confirm
    monkeypatch.setattr(
        playbackmanager, 'get_setting_int',
        lambda setting, **_kwargs: (2 if show_still else 0) if setting == 'playedInARow' else 1,
    )
    monkeypatch.setattr(playbackmanager, 'get_setting_bool', lambda setting, **_kwargs: False)
    monkeypatch.setattr(playbackmanager, 'event', lambda **kwargs: None)
    monkeypatch.setattr(playbackmanager, 'UpNext', lambda *args, **kwargs: next_page)
    monkeypatch.setattr(playbackmanager, 'StillWatching', lambda *args, **kwargs: still_page)
    monkeypatch.setattr(playbackmanager, 'clear_property', lambda key: None)
    manager = manager_with_recorders()
    manager.state.include_watched = False
    manager.state.current_episode_id = 1
    manager.state.track = track
    manager.state.play_mode = mode
    manager.state.played_in_a_row = 2

    def fake_show(episode, _next_page, _still_page, queue_next=False):
        if queue_next:
            manager.state.queued = manager.api.queue_next_item(episode)
        return (not show_still, show_still, expired, False)

    manager.show_popup_and_wait = fake_show
    episode = {'episodeid': 2, 'playcount': 0}
    result = manager.launch_popup(episode)
    assert result[0] is plays
    assert manager.state.played_in_a_row == expected_count
    if plays and (mode == 1 or show_still):
        # Ask mode and Still Watching skip queueing and play directly on confirm
        assert manager.api.queue_calls == 0
        assert manager.player.playnext_calls == 0
        assert manager.api.kodi_items_played == [episode]
    else:
        assert manager.player.playnext_calls == (1 if (plays and watch_now) else 0)
        assert manager.api.kodi_items_played == []


def test_demo_seek_runs_once_per_file_and_clamps_short_files(monkeypatch):
    from types import SimpleNamespace
    from state import State
    monkeypatch.setattr(playbackmanager, 'get_setting_bool', lambda setting, **_kwargs: True)
    monkeypatch.setattr(State, '_shared_state', {})
    manager = manager_with_recorders()
    manager.state = State()
    seeks, shown = [], []
    manager.player.seekTime = seeks.append
    manager.demo = SimpleNamespace(show=lambda: shown.append(True), hide=lambda: None)
    manager.handle_demo('first.mkv', 10)
    manager.handle_demo('first.mkv', 10)
    manager.handle_demo('second.mkv', 200)
    assert seeks == [0, 185]
    assert shown == [True, True]


def test_demo_seek_error_does_not_repeat_each_tick(monkeypatch):
    from types import SimpleNamespace
    from state import State
    monkeypatch.setattr(playbackmanager, 'get_setting_bool', lambda setting, **_kwargs: True)
    monkeypatch.setattr(State, '_shared_state', {})
    manager = manager_with_recorders()
    manager.state = State()
    attempts = []

    def failed_seek(target):
        attempts.append(target)
        raise RuntimeError('seek unavailable')
    manager.player.seekTime = failed_seek
    manager.demo = SimpleNamespace(show=lambda: None, hide=lambda: None)
    manager.handle_demo('first.mkv', 200)
    manager.handle_demo('first.mkv', 200)
    assert attempts == [185]


def test_library_playback_runs_demo_before_notification_window(monkeypatch):
    from types import SimpleNamespace
    import monitor as monitor_module
    from player import UpNextPlayer
    monkeypatch.setattr(monitor_module, 'get_property', lambda key: '')
    monkeypatch.setattr(monitor_module, 'get_setting_bool', lambda *args, **kwargs: False)
    service = monitor_module.UpNextMonitor.__new__(monitor_module.UpNextMonitor)
    player = UpNextPlayer()
    player.enable_tracking()
    player.set_last_file(None)
    player.isExternalPlayer = lambda: False
    player.getPlayingFile = lambda: 'library.mkv'
    player.getTime = lambda: 10
    player.getTotalTime = lambda: 200
    calls = []
    service.player = player
    service.api = SimpleNamespace(notification_time=lambda **kwargs: 30)
    service.playback_manager = SimpleNamespace(handle_demo=lambda *args: calls.append(args))
    service._check_playback()
    assert calls == [('library.mkv', 200)]
