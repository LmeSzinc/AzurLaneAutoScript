from module.config.config_updater import ConfigUpdater


class TestShipyardMigration:
    def test_positions_include_both_rarities(self):
        old = {'Shipyard': {
            'Shipyard': {'ResearchSeries': 2, 'ShipIndex': 6},
            'ShipyardDr': {'ResearchSeries': 4, 'ShipIndex': 3},
        }}

        updated = ConfigUpdater().config_update(old)['Shipyard']

        assert updated['Shipyard']['ShipName'] == 'gascogne'
        assert updated['ShipyardDr']['ShipName'] == 'agir'
