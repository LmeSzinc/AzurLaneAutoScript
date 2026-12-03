"""Port shop golden results; awaiting human review of collection/ images."""
from module.base.utils import area_offset
from module.testing.screenshot import image

from module.os_shop.port_shop import PortShop


def port_shop_items(main):
    """Run port shop recognition and flatten the items into plain tuples."""
    items = main.os_shop_get_items()
    actual = [
        (item.grid_row, item.grid_col, item.name, item.amount, item.price,
         item.count, item.total_count, item.cost)
        for item in items
    ]
    regions = []
    for item in items:
        regions.append((item.button, '#{}-{} {}'.format(item.grid_row, item.grid_col, item.name)))
        regions.append((area_offset(main.os_shop_items.price_area, offset=item.button[:2]),
                        'price={} amount={}'.format(item.price, item.amount)))
    main.device.review(actual, regions)
    return actual


class TestNYCityCN:
    @image('os_shop/NY_end.png', server='cn')
    def test_last_section_with_sold_out_items(self, main: PortShop):
        # The last section of NY City has only 3 items, aligned to the left, so
        # they are at column 0, 1 and 2. The first two are sold out and their icons
        # are darkened, so they are not recognized at all. The third one at column 2
        # is outside of the buy button, its price is read directly.
        assert port_shop_items(main) == [
            (1, 2, 'LoggerObscureT6', 1, 30000, 2, 3, 'YellowCoins'),
        ]


class TestLiverpoolCN:
    @image('os_shop/Liverpool_end.png', server='cn')
    def test_last_row_fourth_item_price_restored_from_zero(self, main: PortShop):
        # The last row has 4 items, so they are at column 0 to 3. The buy button
        # covers the price of the item at column 3, which is read as 0 and restored
        # to 1 by the item name. Sold out items and the empty column 4 are not recognized.
        assert port_shop_items(main) == [
            (0, 0, 'PurpleCoins', 1, 100, 400, 400, 'YellowCoins'),
            (0, 2, 'DevelopmentMaterialT2', 1, 5, 10, 10, 'PurpleCoins'),
            (0, 3, 'DevelopmentMaterialT1', 1, 1, 10, 10, 'PurpleCoins'),
            (1, 0, 'PurpleCoins', 1, 100, 610, 610, 'YellowCoins'),
            (1, 2, 'DevelopmentMaterialT2', 1, 5, 11, 11, 'PurpleCoins'),
            (1, 3, 'DevelopmentMaterialT1', 1, 1, 11, 11, 'PurpleCoins'),
        ]


class TestGibraltarCN:
    @image('os_shop/Gibraltar_end.png', server='cn')
    def test_last_row_fourth_item_price_restored_from_zero(self, main: PortShop):
        # The last row has 5 items. The buy button covers column 3 and column 4,
        # the icon at column 4 is darkened by the button and not recognized,
        # the price at column 3 is restored from 0 to 5.
        assert port_shop_items(main) == [
            (0, 0, 'METARedBookT1', 1, 5, 10, 10, 'PurpleCoins'),
            (0, 1, 'SupercavitationGenerator', 1, 5, 20, 20, 'PurpleCoins'),
            (0, 2, 'NeuroplasticProstheticArm', 1, 5, 20, 20, 'PurpleCoins'),
            (0, 3, 'NanoceramicAlloy', 1, 5, 20, 20, 'PurpleCoins'),
            (0, 4, 'CrystallizedHeatResistantSteel', 1, 5, 20, 20, 'PurpleCoins'),
            (1, 0, 'METARedBookT1', 1, 5, 10, 10, 'PurpleCoins'),
            (1, 1, 'SupercavitationGenerator', 1, 5, 20, 20, 'PurpleCoins'),
            (1, 2, 'NeuroplasticProstheticArm', 1, 5, 20, 20, 'PurpleCoins'),
            (1, 3, 'NanoceramicAlloy', 1, 5, 20, 20, 'PurpleCoins'),
        ]


class TestStPetersburgCN:
    @image('os_shop/StPetersburg_end.png', server='cn')
    def test_last_row_fourth_item_price_restored_from_truncated_digit(self, main: PortShop):
        # The buy button covers the last digit of the item at column 3 in the last row,
        # 500 is read as 5 and restored to 500 by the item name.
        # The item at column 4 is covered by the button and not recognized.
        assert port_shop_items(main) == [
            (0, 0, 'RepairPackFull2', 1, 2500, 2, 2, 'YellowCoins'),
            (0, 1, 'RepairPackFull', 1, 1000, 6, 6, 'YellowCoins'),
            (1, 0, 'GearPartSpecialized', 1, 300, 2, 2, 'PurpleCoins'),
            (1, 1, 'GearPartPrototype', 1, 100, 2, 2, 'PurpleCoins'),
            (1, 3, 'OrdnanceTestingReportT3', 1, 500, 1, 1, 'PurpleCoins'),
        ]
