from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from module.exception import GameStuckError
from module.handler.assets import POPUP_CANCEL
from module.shipyard.assets import (
    SHIPYARD_CONFIRM_DEV, SHIPYARD_CONFIRM_FATE, SHIPYARD_IN_DEV, SHIPYARD_IN_FATE,
    SHIPYARD_MINUS_DEV, SHIPYARD_MINUS_FATE, SHIPYARD_PLUS_DEV, SHIPYARD_PLUS_FATE,
    SHIPYARD_RESEARCH_COMPLETE,
)
from module.shipyard.portrait import PORTRAIT_AREA, SHIPYARD_PORTRAITS
from module.shipyard.shipyard_reward import RewardShipyard
from module.shipyard.ui_globals import OCR_SHIPYARD_TOTAL_DEV, SHIPYARD_FACE_GRID, ShipyardTotal


class TestShipyardSelection:
    def test_inventory_follows_ship_after_claim(self, monkeypatch):
        def frame(slot, dy=0):
            image = np.zeros((720, 1280, 3), dtype=np.uint8)
            left, top, right, bottom = SHIPYARD_FACE_GRID.buttons[slot - 1].crop(PORTRAIT_AREA).area
            image[top + dy:bottom + dy, left:right] = SHIPYARD_PORTRAITS['roon'].image[:, :, None]
            return image

        lowered = frame(6, dy=17)
        selected = frame(6)
        claimed = frame(5)
        ship = object.__new__(RewardShipyard)
        ship.device = Mock(image=lowered)
        ship.device.screenshot.side_effect = [None] * 16 + [GameStuckError]
        monkeypatch.setattr('module.base.timer.time', lambda: 1 + ship.device.screenshot.call_count * 0.5)
        ship._shipyard_set_series = Mock(return_value=True)
        ship._shipyard_handle_fate_help = lambda: False
        ship._shipyard_in_ui = lambda: True
        ship.appear = lambda button, **kwargs: button == SHIPYARD_RESEARCH_COMPLETE and ship.device.image is selected
        ship.device.click.side_effect = lambda button: setattr(ship.device, 'image', selected)
        ship._shipyard_get_ship = lambda: setattr(ship.device, 'image', claimed)
        # The fifth slot has two blueprints and the old sixth slot has seven.
        inventory = {(1048, 688, 1093, 718): 2, (1229, 688, 1274, 718): 7}
        monkeypatch.setattr(ShipyardTotal, 'ocr', lambda reader, image: inventory[reader.buttons[0]])

        assert ship.shipyard_set_focus('roon') is True
        ship.device.click.assert_called_once_with(SHIPYARD_FACE_GRID.buttons[5])
        assert ship._shipyard_get_bp_count() == 2


class TestShipyardBuy:
    @pytest.fixture
    def shipyard(self, monkeypatch):
        ship = object.__new__(RewardShipyard)
        ship.config = SimpleNamespace()
        ship.device = Mock()
        ship.ui_ensure = Mock()
        ship._shipyard_get_bp_count = Mock(return_value=0)
        ship._shipyard_set_series = Mock(return_value=True)
        ship._shipyard_select_ship = Mock(return_value=True)
        monkeypatch.setattr('module.base.timer.time', lambda: 1 + ship.device.screenshot.call_count * 0.5)
        ship.device.image = 'DEV'
        panels = {'DEV': (SHIPYARD_IN_DEV, SHIPYARD_CONFIRM_DEV),
                  'FATE': (SHIPYARD_IN_FATE, SHIPYARD_CONFIRM_FATE),
                  'popup': (POPUP_CANCEL,)}
        ship.appear = lambda button, **kwargs: button in panels[ship.device.image]
        ship.device.click.side_effect = lambda button: setattr(ship.device, 'image', 'popup')
        ship.story_skip = lambda: False
        ship.info_bar_count = lambda: 0
        return ship

    @pytest.mark.parametrize('rarity, limits, expected', [
        ('PR', [3, 2, 0], [3, 2]),
        ('DR', [3, 8], [3, 3]),
    ])
    def test_buy_across_dev_and_fate(self, shipyard, rarity, limits, expected):
        orders = []
        quantity = 0

        def read_total():
            if orders:
                return SHIPYARD_PLUS_FATE, SHIPYARD_MINUS_FATE, quantity
            return SHIPYARD_PLUS_DEV, SHIPYARD_MINUS_DEV, quantity

        def adjust(button, n, interval):
            nonlocal quantity
            quantity = min(quantity + n, limits[len(orders)])

        def confirm(text):
            nonlocal quantity
            orders.append(quantity)
            quantity = 0
            shipyard.device.image = 'FATE'
            return True

        shipyard._shipyard_bp_rarity = rarity
        shipyard.device.multi_click.side_effect = adjust
        shipyard._shipyard_get_total = read_total
        # The DEV preview shows MAX before the first order is submitted.
        shipyard._shipyard_cannot_strengthen = lambda: not orders and quantity == 3
        shipyard.handle_popup_confirm = confirm

        shipyard.shipyard_run('ibuki' if rarity == 'PR' else 'azuma', 6)

        assert orders == expected
        assert hasattr(shipyard.config, 'Shipyard_LastRun') == (rarity == 'PR')
        assert hasattr(shipyard.config, 'ShipyardDr_LastRun') == (rarity == 'DR')

    def test_wait_for_both_quantity_buttons_without_reselecting_ship(self, shipyard, monkeypatch):
        appear = shipyard.appear

        def visible(button, **kwargs):
            frame = shipyard.device.screenshot.call_count
            if button == SHIPYARD_MINUS_DEV:
                return frame == 0 or frame >= 12
            if button == SHIPYARD_PLUS_DEV:
                return frame > 0
            return appear(button, **kwargs)

        shipyard.appear = visible
        shipyard.device.screenshot.side_effect = [None] * 24 + [GameStuckError]
        # The intermediate frame shows a stale quantity from the preceding panel.
        total = Mock(buttons=OCR_SHIPYARD_TOTAL_DEV.buttons)
        total.ocr.side_effect = lambda image: 2 if shipyard.device.screenshot.call_count >= 12 else 0
        monkeypatch.setattr('module.shipyard.ui.OCR_SHIPYARD_TOTAL_DEV', total)
        shipyard._shipyard_buy_confirm = Mock()

        assert shipyard.shipyard_run('ibuki', 2)
        shipyard._shipyard_select_ship.assert_called_once_with('ibuki')
        shipyard.device.multi_click.assert_not_called()
        shipyard._shipyard_buy_confirm.assert_called_once_with(2, 'BP_BUY')

    def test_unreadable_quantity_does_not_confirm_or_repeat_purchase(self, shipyard):
        def confirm(text):
            shipyard.device.image = 'DEV'
            return True

        shipyard.handle_popup_confirm = Mock(side_effect=confirm)
        shipyard.device.screenshot.side_effect = [None] * 30 + [GameStuckError]

        def read_total():
            amount = '' if shipyard.handle_popup_confirm.called else '2'
            return SHIPYARD_PLUS_DEV, SHIPYARD_MINUS_DEV, OCR_SHIPYARD_TOTAL_DEV.after_process(amount)

        shipyard._shipyard_get_total = read_total
        with pytest.raises(GameStuckError):
            shipyard.shipyard_run('ibuki', 2)

        shipyard.device.click.assert_called_once_with(SHIPYARD_CONFIRM_DEV)
        shipyard.handle_popup_confirm.assert_called_once_with('BP_BUY')
        assert not hasattr(shipyard.config, 'Shipyard_LastRun')

    def test_owned_blueprints_do_not_require_purchase_popup(self, shipyard):
        shipyard.device.click.side_effect = None
        shipyard._shipyard_get_bp_count = Mock(side_effect=[2, 0])
        shipyard._shipyard_get_total = lambda: (SHIPYARD_PLUS_DEV, SHIPYARD_MINUS_DEV,
                                                0 if shipyard.device.click.called else 2)
        shipyard.handle_popup_confirm = Mock()

        assert shipyard._shipyard_use()
        shipyard.handle_popup_confirm.assert_not_called()
        assert not hasattr(shipyard.config, 'Shipyard_LastRun')
