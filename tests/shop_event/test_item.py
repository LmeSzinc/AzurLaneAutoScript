"""Test event shop card recognition."""
import pytest

from module.ocr.ocr import Ocr
from module.shop_event.item import CounterOcr, EventShopItem


class TestCounterOcr:
    ocr = CounterOcr([], name='Test_counter_ocr')

    @pytest.mark.parametrize('raw, expected', [
        ('0/500', [0, 500]),
        ('500/500', [500, 500]),
        ('15/15', [15, 15]),
        ('14/15', [14, 15]),
    ])
    def test_parse_valid_counter(self, raw, expected):
        assert self.ocr.parse_result(raw) == expected

    @pytest.mark.parametrize('raw', [
        '', '/', '/500', '500/', '500', '500/50', '0/0', '1/2/3',
    ])
    def test_parse_invalid_counter(self, raw):
        assert self.ocr.parse_result(raw) == [0, 0]

    def test_ocr_invalid_counter_returns_sentinel(self, monkeypatch):
        monkeypatch.setattr(Ocr, 'ocr', lambda *args, **kwargs: ['/', '500/500'])

        assert self.ocr.ocr([None, None], direct_ocr=True) == [[0, 0], [500, 500]]


class TestItemClassification:
    def test_event_item_uses_price_and_original_limit(self):
        item = object.__new__(EventShopItem)
        item.price = 135
        item.total_count = 15
        item.name = 'Unknown'

        item.correct_name_and_cost()

        assert item.name == 'GearDesignPlan'
        assert item.cost == 'pt'
