from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from module.shipyard.assets import (
    SHIPYARD_CONFIRM_DEV, SHIPYARD_CONFIRM_FATE, SHIPYARD_IN_DEV, SHIPYARD_IN_FATE,
    SHIPYARD_MINUS_DEV, SHIPYARD_MINUS_FATE, SHIPYARD_PLUS_DEV, SHIPYARD_PLUS_FATE,
)
from module.shipyard.shipyard_reward import RewardShipyard
from module.shipyard.ui_globals import OCR_SHIPYARD_TOTAL_DEV, SHIPYARD_FACE_GRID


class TestShipyardBuy:
    @pytest.fixture
    def shipyard(self, monkeypatch):
        ship = object.__new__(RewardShipyard)
        ship.config = SimpleNamespace()
        ship.device = Mock()
        monkeypatch.setattr('module.base.timer.time', lambda: 1 + ship.device.screenshot.call_count * 0.5)
        ship.appear = lambda button, **kwargs: button in (SHIPYARD_IN_DEV, SHIPYARD_CONFIRM_DEV)
        ship.story_skip = lambda: False
        ship.info_bar_count = lambda: 0
        return ship

    @pytest.fixture
    def portrait(self):
        return SimpleNamespace(name='Target', locate=lambda image: (SHIPYARD_FACE_GRID.buttons[2], True))

    @pytest.mark.parametrize('rarity, limits, expected', [
        ('PR', [3, 2, 0], [3, 2]),
        ('DR', [3, 8], [3, 3]),
    ])
    def test_buy_across_dev_and_fate(self, shipyard, portrait, rarity, limits, expected):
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
            shipyard.appear = lambda button, **kwargs: button in (SHIPYARD_IN_FATE, SHIPYARD_CONFIRM_FATE)
            return True

        shipyard._shipyard_bp_rarity = rarity
        shipyard.device.multi_click.side_effect = adjust
        shipyard._shipyard_get_total = read_total
        # The DEV preview shows MAX before the first order is submitted.
        shipyard._shipyard_cannot_strengthen = lambda: not orders and quantity == 3
        shipyard.handle_popup_confirm = confirm

        shipyard._shipyard_buy(portrait, 6)

        assert orders == expected
        assert hasattr(shipyard.config, 'Shipyard_LastRun') == (rarity == 'PR')
        assert hasattr(shipyard.config, 'ShipyardDr_LastRun') == (rarity == 'DR')

    def test_unreadable_quantity_does_not_confirm_or_repeat_purchase(self, shipyard, portrait):
        shipyard.handle_popup_confirm = Mock(return_value=True)

        def read_total():
            amount = '' if shipyard.handle_popup_confirm.called else '2'
            return SHIPYARD_PLUS_DEV, SHIPYARD_MINUS_DEV, OCR_SHIPYARD_TOTAL_DEV.after_process(amount)

        shipyard._shipyard_get_total = read_total
        shipyard._shipyard_buy(portrait, 2)

        shipyard.device.click.assert_called_once_with(SHIPYARD_CONFIRM_DEV)
        shipyard.handle_popup_confirm.assert_called_once_with('BP_BUY')
        assert not hasattr(shipyard.config, 'Shipyard_LastRun')

    def test_owned_blueprints_do_not_require_purchase_popup(self, shipyard, portrait):
        shipyard._shipyard_get_bp_count = Mock(side_effect=[2, 0])
        shipyard._shipyard_get_total = lambda: (SHIPYARD_PLUS_DEV, SHIPYARD_MINUS_DEV,
                                               0 if shipyard.device.click.called else 2)
        shipyard.handle_popup_confirm = Mock()

        assert shipyard._shipyard_use(portrait)
        shipyard.handle_popup_confirm.assert_not_called()
        assert not hasattr(shipyard.config, 'Shipyard_LastRun')
