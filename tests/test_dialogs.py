# -*- coding: utf-8 -*-
# GNU General Public License v2.0 (see COPYING or https://www.gnu.org/licenses/gpl-2.0.txt)

from types import SimpleNamespace

import pytest
import stillwatching
import upnext


def dialog_with_controls(dialog_class, controls):
    page = dialog_class.__new__(dialog_class)
    page.item = None
    page.progress_control = None
    page.cancel = page.watchnow = page.stillwatching = False
    page.closed = False
    page.properties = {}
    page.setProperty = lambda key, value: page.properties.update({key: value})
    page.close = lambda: setattr(page, 'closed', True)

    def get_control(control_id):
        if control_id not in controls:
            raise RuntimeError('control absent')
        return SimpleNamespace(control_id=control_id, setLabel=lambda label: None,
                               setPercent=lambda percent: None)

    page.getControl = get_control
    return page


@pytest.mark.parametrize('dialog_class', (upnext.UpNext, stillwatching.StillWatching))
def test_back_cancels_without_selecting_next(dialog_class):
    page = dialog_with_controls(dialog_class, {3012, 3013})
    page.onAction(92)
    assert page.closed and page.is_cancel()
    assert not page.watchnow and not page.stillwatching


@pytest.mark.parametrize('dialog_class', (upnext.UpNext, stillwatching.StillWatching))
def test_stop_closes_without_selecting_next(dialog_class):
    page = dialog_with_controls(dialog_class, {3012, 3013})
    page.onAction(13)
    assert page.closed
    assert not page.watchnow and not page.stillwatching


@pytest.mark.parametrize('dialog_class', (upnext.UpNext, stillwatching.StillWatching))
def test_confirm_selects_next_and_close_cancels(monkeypatch, dialog_class):
    monkeypatch.setattr(upnext, 'get_setting_bool', lambda setting, **_kwargs: False)
    page = dialog_with_controls(dialog_class, {3012, 3013})
    page.onClick(3012)
    assert page.closed
    assert page.watchnow or page.stillwatching
    page = dialog_with_controls(dialog_class, {3012, 3013})
    page.onClick(3013)
    assert page.closed and page.is_cancel()
    assert not page.watchnow and not page.stillwatching
