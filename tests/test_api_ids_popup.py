# -*- coding: utf-8 -*-
# GNU General Public License v2.0 (see COPYING or https://www.gnu.org/licenses/gpl-2.0.txt)
# pylint: disable=missing-docstring,protected-access

import api as api_module
from api import Api
from stillwatching import StillWatching
from upnext import UpNext


def make_api(monkeypatch, calls):
    Api._shared_state.clear()
    Api.queued_item = None

    def fake_jsonrpc(method=None, id=None, params=None, **_kwargs):  # pylint: disable=redefined-builtin
        calls.append(method)
        if method == 'Player.GetActivePlayers':
            return {'result': [{'playerid': 1, 'type': 'video'}]}
        if method == 'Player.GetProperties':
            return {'result': {'playlistid': 1}}
        return {'result': {}}

    monkeypatch.setattr(api_module, 'jsonrpc', fake_jsonrpc)
    return Api()


def test_invalid_provider_notification_time_falls_back(monkeypatch):
    api = make_api(monkeypatch, [])
    api.data = {'notification_time': 'at the credits'}
    # Falls through to the configured default instead of raising
    assert api.notification_time(total_time=100) is not None
    api.data = {'notification_time': '45'}
    assert api.notification_time(total_time=100) == 45
    api.data = {'notification_offset': 'bogus'}
    assert api.notification_time(total_time=100) is not None


def run_set_info(page_class, item):
    page = page_class.__new__(page_class)
    page.item = item
    properties = {}
    page.setProperty = lambda key, value: properties.update({key: value})
    page.set_info()
    return properties


def test_set_info_tolerates_minimal_provider_item():
    for page_class in (UpNext, StillWatching):
        props = run_set_info(page_class, {'title': 'Pilot'})
        assert props['title'] == 'Pilot'
        assert props['seasonepisode'] == 'x.'
        props = run_set_info(page_class, {
            'title': 'Pilot', 'season': 1, 'episode': 2,
            'art': {'tvshow.poster': 'poster.jpg'}, 'rating': 'high'})
        assert props['seasonepisode'] == '1x2.'
        assert props['poster'] == 'poster.jpg'
        assert props['rating'] == ''
        props = run_set_info(page_class, None)
        assert props == {}
