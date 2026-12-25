"""Test event shop card recognition."""
from pathlib import Path
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

import module.config.server as server
from module.base.button import ButtonGrid
from module.base.utils import load_image
from module.ocr.ocr import Ocr
from module.shop_event.assets import TEMPLATE_COUNTER_PREFIX
from module.shop_event.item import (DELTA_ITEM, GRID_SHAPE, ITEM_SHAPE, PRICE_BACKGROUND_COLOR, CounterOcr,
                                    EventShopItem, EventShopItemGrid)


class TestEventShopItemGrid:
    @pytest.mark.parametrize('red_width, expected', [(0, None), (10, None), (30, 'unobtained')])
    def test_unobtained_tag_tolerates_white_text_but_not_small_red_details(self, red_width, expected):
        label = np.full((22, 47, 3), 255, dtype=np.uint8)
        label[:, :red_width] = (255, 72, 72)

        assert EventShopItemGrid.predict_tag(label) == expected

    def test_price_ocr_ignores_label_border_when_removing_currency_icon(self):
        price_ocr = EventShopItemGrid(None, {}).price_ocr
        label = np.full((29, 100, 3), PRICE_BACKGROUND_COLOR, dtype=np.uint8)
        label[6:23, 20:36] = 255
        label[6:23, 44:48] = 255
        expected = price_ocr.pre_process(label)
        label[0] = 255

        assert expected.shape[1] == 60
        np.testing.assert_array_equal(price_ocr.pre_process(label)[1:], expected[1:])

    def test_price_bars_keep_sold_out_and_locked_slots_but_not_empty_cells(self):
        grid = ButtonGrid(origin=DELTA_ITEM[:2], delta=GRID_SHAPE, button_shape=ITEM_SHAPE, grid_shape=(3, 1))
        shop_items = EventShopItemGrid(grid, {})
        image = np.zeros((GRID_SHAPE[1], GRID_SHAPE[0] * 3, 3), dtype=np.uint8)
        for x in (0, GRID_SHAPE[0]):
            image[164:193, x + 28:x + 128] = PRICE_BACKGROUND_COLOR
        shop_items.counter_ocr.ocr = Mock(return_value=[(0, 1), (4, 4)])
        shop_items.price_ocr.ocr = Mock(return_value=[300, 2000])

        sold, locked = shop_items.predict(image)

        assert sold.count == 0
        assert locked.is_locked_meta
        assert locked.button == grid[1, 0].button


class TestCounterOcr:
    ocr = CounterOcr([], name='Test_counter_ocr')

    @pytest.mark.parametrize('region, width, lang, threshold', [
        ('cn', 68, 'azur_lane', 128),
        ('en', 42, 'cnocr', 216),
        ('jp', 54, 'azur_lane_jp', 128),
        ('tw', 68, 'cnocr', 128),
    ])
    def test_counter_crops_localized_prefix_at_the_detected_start(
            self, monkeypatch, request, region, width, lang, threshold):
        monkeypatch.chdir(Path(__file__).resolve().parents[2])
        monkeypatch.setattr(server, 'server', region)
        asset = TEMPLATE_COUNTER_PREFIX
        asset.resource_release()
        request.addfinalizer(asset.resource_release)
        prefix = asset.image
        assert prefix.shape[:2] == (16, width)
        if region == 'tw':
            assert asset.raw_file['tw'] == asset.raw_file['cn']
        shop_items = EventShopItemGrid(None, {})
        assert shop_items.counter_ocr.lang == lang
        assert shop_items.counter_ocr.threshold == threshold
        assert shop_items.price_ocr.lang == ('azur_lane_jp' if region == 'jp' else 'azur_lane')
        for start in (1, 10):
            label = np.full((16, 123, 3), 255, dtype=np.uint8)
            label[:, start:start + width] = prefix
            label[2:14, start + width + 1] = (106, 120, 131)
            expected = Ocr.pre_process(shop_items.counter_ocr, label[:, start + width:])
            np.testing.assert_array_equal(shop_items.counter_ocr.pre_process(label), expected)

    @pytest.mark.parametrize('raw, expected', [
        ('0/500', [0, 500]),
        ('500/500', [500, 500]),
        ('15/15', [15, 15]),
        ('14/15', [14, 15]),
    ])
    def test_parse_valid_counter(self, raw, expected):
        assert self.ocr.parse_result(raw) == expected

    @pytest.mark.parametrize('raw', [
        '', '/', '/500', '500/', '44', '500', '500/50', '0/0', '1/2/3', '00/100',
    ])
    def test_parse_invalid_counter(self, raw):
        assert self.ocr.parse_result(self.ocr.after_process(raw)) == [0, 0]

    def test_ocr_invalid_counter_returns_sentinel(self, monkeypatch):
        monkeypatch.setattr(Ocr, 'ocr', lambda *args, **kwargs: ['/', '500/500'])

        assert self.ocr.ocr([None, None], direct_ocr=True) == [[0, 0], [500, 500]]


class TestItemClassification:
    @pytest.mark.parametrize('price, total, expected', [
        (135, 15, 'GearDesignPlan'),
        (500, 30, 'PR'),
        (1000, 1, 'EventItem'),
        (1000, 2, 'EventItem'),
        (1000, 10, 'DR'),
        (2000, 1, 'EventItem'),
        (2000, 2, 'EventItem'),
        (2000, 4, 'Meta'),
        (2000, 10, 'SkinBox'),
        (3000, 1, 'EventItem'),
        (10000, 1, 'EventItem'),
        (8000, 1, 'ShipSSR'),
        (8000, 5, 'ShipSSR'),
    ])
    def test_event_item_uses_price_and_original_limit(self, unmatched_item, price, total, expected):
        item = unmatched_item(price, total)

        assert item.name == expected
        assert item.cost == 'pt'
        assert item.group is not None

    @pytest.mark.parametrize('name, price, total', [
        ('CatT1', 250, 10), ('CatT3', 3000, 2), ('BoxT4', 300, 4),
        ('Cube', 3000, 1),
        ('EventItem', 300, 1), ('EventItem', 8000, 1), ('EventItem', 2000, 1),
        ('Coin', 500, 5), ('CatT2', 500, 5), ('GachaTicket', 500, 5),
        ('Chip', 300, 10), ('Cube', 300, 10),
        ('BookT3', 300, 15), ('ExpBookT1', 200, 20),
        ('PlateGeneralT3', 30, 30), ('GachaTicket', 500, 10),
    ])
    def test_price_lookup_keeps_matched_template(self, name, price, total):
        item = object.__new__(EventShopItem)
        item.name, item.price, item.total_count = name, price, total

        item.correct_name_and_cost(has_urpt=True)

        assert item.name == name
        assert item.cost == 'pt'

    @pytest.mark.parametrize('price, total', [
        (300, 10), (500, 5), (500, 10), (2000, 3), (8000, 2), (10000, 5), (41000, 5),
        (300, 1), (200, 1), (300, 15), (200, 20),
        (6000, 1), (1000, 8), (50, 20), (50, 30), (200, 2), (80, 2), (20, 30),
        (250, 10), (3000, 2), (300, 4),
        # Only present in separate META and island shops.
        (80, 4), (200, 4), (400, 10), (100, 6), (150, 5),
        (2, 100), (100, 20), (5, 20), (15, 99), (200, 5),
    ])
    def test_unresolved_offer_has_no_filter_priority(self, unmatched_item, price, total):
        item = unmatched_item(price, total)

        assert not item.is_known_item()
        assert item.group is None
        assert not item.is_ship

    @pytest.mark.parametrize('price, total, expected, cost', [
        (200, 1, 'ShipUR', 'URpt'), (300, 1, 'ShipUR', 'URpt'),
        (1, 350, 'Coin', 'URpt'), (150, 500, 'URpt', 'pt'),
    ])
    def test_dual_currency_offers(self, unmatched_item, price, total, expected, cost):
        item = unmatched_item(price, total, has_urpt=True)

        assert (item.name, item.cost) == (expected, cost)


class TestItemTemplates:
    folder = Path(__file__).resolve().parents[2] / 'assets/shop/event'

    def load_templates(self):
        shop_items = EventShopItemGrid(grids=None, templates={})
        shop_items.load_template_folder(str(self.folder))
        return shop_items

    @pytest.mark.parametrize('group, price, total', [('PR', 500, 10), ('DR', 1000, 10)])
    def test_blueprint_templates_match_after_scrolling(self, group, price, total):
        shop_items = self.load_templates()
        assert group in shop_items.templates
        for path in self.folder.glob(f'{group}*.png'):
            item = object.__new__(EventShopItem)
            item.name, item.price, item.total_count = path.stem, price, total
            assert item.name == group
            image = load_image(str(path))
            for offset in (-2, 0, 2):
                item.name = shop_items.match_template(np.roll(image, offset, axis=0))
                assert item.name == group
                item.correct_name_and_cost()
                item.predict_genre()
                assert (item.group, item.tier) == (group.lower(), None)

    def test_shop_templates_match_after_scrolling(self):
        shop_items = self.load_templates()
        for name in ('PlateGeneralT3', 'PlateGunT3', 'PlateTorpedoT3', 'PlateAntiairT3', 'PlatePlaneT3',
                     'CatT1', 'CatT2', 'CatT3', 'BoxT4', 'Chip', 'Chip_5', 'BookT3', 'ExpBookT1_2'):
            image = load_image(str(self.folder / (name + '.png')))
            matched = shop_items.match_template(np.roll(image, 2, axis=0))
            assert matched.split('_')[0] == name.split('_')[0]

    def test_shop_templates_match_after_fractional_scroll(self):
        shop_items = self.load_templates()
        # Chip and Cube can share a price and limit, as can Coin and CatT2.
        shift = np.float32([[1, 0, 0.5], [0, 1, 0.25]])
        for name in ('Chip_4', 'Cube', 'Coin', 'CatT2', 'PlateGeneralT3'):
            image = load_image(str(self.folder / (name + '.png')))
            image = cv2.warpAffine(image, shift, ITEM_SHAPE, borderMode=cv2.BORDER_REPLICATE)
            assert shop_items.match_template(image).split('_')[0] == name.split('_')[0]
