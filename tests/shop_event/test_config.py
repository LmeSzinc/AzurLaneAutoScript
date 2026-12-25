import pytest

from module.config.config_generated import GeneratedConfig
from module.config.config_updater import ConfigUpdater


class TestEventShopFilterMigration:
    @pytest.mark.parametrize('old, expected', [
        ('EquipUR', 'EventItem'),
        ('EquipSSR', 'EventItem > GearDesignPlan'),
        ('EquipSSR > Cube', 'EventItem > GearDesignPlan > Cube'),
        ('EquipUR > EquipSSR > Cube > GachaTicket\n> Array',
         'EventItem > GearDesignPlan > Cube > GachaTicket\n> Array'),
        ('Cube > EquipUR > GearDesignPlan > EventItem', 'Cube > EventItem > GearDesignPlan'),
        ('EventItem > ShipSSR > EquipSSR > Cube', 'EventItem > ShipSSR > GearDesignPlan > Cube'),
        ('GearDesignPlan > Cube > EquipSSR', 'GearDesignPlan > Cube > EventItem'),
        ('EquipSSR > Cube > GearDesignPlan > EquipSSR > EventItem', 'EventItem > GearDesignPlan > Cube'),
        ('EquipUR > Cube > EquipSSR', 'EventItem > Cube > GearDesignPlan'),
        ('prS8 ＞ equip ssr ＞ DRS9 ＞ PRS9 ＞ DR', 'PR ＞ EventItem ＞ GearDesignPlan ＞ DR'),
        ('EventItem > Cube', 'EventItem > Cube'),
        ('DR > Chip > DRS8 > PRS1 > PR', 'DR > Chip > PR'),
        ('GearDesignPlan > ShipUR > Oil', 'GearDesignPlan > ShipUR > Oil'),
        ('EquipSR > EquipSSRExtra > DRShip > PRS10 > EquipUR', 'EquipSR > EquipSSRExtra > DRShip > PRS10 > EventItem'),
        ('', GeneratedConfig.EventShop_CustomFilter),
    ])
    def test_event_shop_filter_migration(self, old, expected):
        updater = ConfigUpdater()
        data = {'EventShop': {'EventShop': {'PresetFilter': 'custom', 'CustomFilter': old}}}

        updated = updater.config_update(data)

        assert updated['EventShop']['EventShop']['CustomFilter'] == expected
        assert updater.config_update(updated)['EventShop']['EventShop']['CustomFilter'] == expected

    def test_event_shop_filter_migration_is_scoped_to_event_shop(self):
        value = 'PRS8 > DRS9'
        data = {'ShopOnce': {'GuildShop': {'Filter': value}},
                'EventShop': {'EventShop': {'PresetFilter': 'all', 'CustomFilter': value}}}

        updated = ConfigUpdater().config_update(data)

        assert updated['ShopOnce']['GuildShop']['Filter'] == value
        assert updated['EventShop']['EventShop']['PresetFilter'] == 'all'
        assert updated['EventShop']['EventShop']['CustomFilter'] == 'PR > DR'
