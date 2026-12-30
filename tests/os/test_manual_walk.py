from functools import partial
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import module.os.fleet as fleet
from module.combat.assets import GET_ITEMS_2, GET_ITEMS_3
from module.map.camera import Camera
from module.os_handler.assets import CLICK_SAFE_AREA


@pytest.fixture
def frame_clock(monkeypatch):
    import module.base.timer as timer
    clock = SimpleNamespace(now=100.)
    monkeypatch.setattr(timer, 'time', lambda: clock.now)
    return clock


@pytest.fixture
def manual(frame_clock):
    return partial(_manual, frame_clock)


def _manual(clock, frames, interval=1., cls=fleet.OSFleet):
    main = object.__new__(cls)
    frames = iter(frames)
    main.device = Mock(image='map')

    def loop(skip_first=True):
        if skip_first:
            yield main.device.image
        for frame in frames:
            clock.now += interval
            main.device.image = frame
            yield frame

    main.loop = loop
    main.tb_message_appear = lambda: main.device.image == 'tb'
    main.is_in_map = lambda: main.device.image in ('map', 'tb')
    main.match_template_color = lambda *a, **kw: main.is_in_map()
    return main


class TestOSGotoTBMessage:
    def test_scan_waits_through_a_gap_between_messages(self, manual, monkeypatch):
        main = manual(['map', 'tb', 'map', 'clear'], interval=0.35)
        main.is_in_map = lambda: True
        main.device.image = 'tb'
        scan = Mock(return_value=True)
        monkeypatch.setattr(Camera, '_update_view', scan)
        assert not main._update_view()
        scan.assert_not_called()
        assert main.device.image == 'clear'
        assert main._update_view()
        scan.assert_called_once()

    def test_portrait_behind_story_does_not_block_dialogue(self, manual):
        main = manual(['story_skip'])
        main.device.image = 'tb'
        main.tb_message_appear = lambda: True
        assert main.handle_tb_message()
        assert main.device.image == 'story_skip'
        assert not main.handle_tb_message()

class TestOSGotoCombat:
    def test_same_reward_is_recorded_and_dismissed_once_after_combat(self, manual, frame_clock):
        main = manual([])
        main.interval_timer = {}
        main.device.image = 'map_get_items'
        # Both templates match this layout. Saving the drop may take the full click interval.
        main.appear = lambda button, **kw: button in (GET_ITEMS_2, GET_ITEMS_3)
        drop = Mock()

        def save_drop(main, before):
            frame_clock.now += 2.5

        drop.handle_add.side_effect = save_drop
        # The end check and the battle status handler see the same screenshot.
        assert main.handle_map_event(drop=drop) == 'map_get_items'
        assert not main.handle_get_items(drop=drop)
        drop.handle_add.assert_called_once_with(main=main, before=2)
        main.device.click.assert_called_once_with(CLICK_SAFE_AREA)
