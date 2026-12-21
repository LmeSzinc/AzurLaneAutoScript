from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock

import pytest

from module.shop_event.clerk import EventShopClerk, ItemNotFoundError


def make_clerk(monkeypatch, counter_results):
    shop_items = Mock()
    results = iter(counter_results)

    def predict(*args, **kwargs):
        count, total_count = next(results)
        return [SimpleNamespace(price=2000, count=count, total_count=total_count)]

    shop_items.predict.side_effect = predict
    monkeypatch.setattr('module.shop_event.clerk.EventShopItemGrid', Mock(return_value=shop_items))
    monkeypatch.setattr(EventShopClerk, 'shop_grid', None)
    clerk = object.__new__(EventShopClerk)
    clerk.event_shop_has_urpt = True
    clerk.ensure_no_info_bar = Mock(return_value=False)
    clerk.config = SimpleNamespace(SHOP_EXTRACT_TEMPLATE=False)
    clerk.device = SimpleNamespace(image=object(), screenshot=Mock())
    return clerk, shop_items


class TestShopGetItems:
    def test_shop_get_items_does_not_reshoot_valid_scan(self, monkeypatch):
        clerk, shop_items = make_clerk(monkeypatch, [(1, 1)])

        clerk.shop_get_items()

        assert shop_items.predict.call_count == 1
        shop_items.predict.assert_called_once_with(clerk.device.image, has_urpt=True, button=None)
        clerk.device.screenshot.assert_not_called()
        clerk.ensure_no_info_bar.assert_called_once_with()

    def test_shop_get_items_reshoots_invalid_counter(self, monkeypatch):
        clerk, shop_items = make_clerk(monkeypatch, [(0, 0), (1, 1)])
        grid = PropertyMock()
        monkeypatch.setattr(EventShopClerk, 'shop_grid', grid)

        items = clerk.shop_get_items()

        assert (items[0].count, items[0].total_count) == (1, 1)
        assert grid.call_count == 2
        assert shop_items.predict.call_count == 2
        clerk.device.screenshot.assert_called_once_with()

    def test_shop_get_items_rejects_persistent_invalid_counter(self, monkeypatch):
        clerk, shop_items = make_clerk(monkeypatch, [(0, 0)] * 3)

        with pytest.raises(ItemNotFoundError):
            clerk.shop_get_items()

        assert shop_items.predict.call_count == 3
        assert clerk.device.screenshot.call_count == 2
