from datetime import datetime

from module.config.utils import get_server_last_update
from module.logger import logger
from module.shipyard.portrait import SHIPYARD_SHIPS
from module.shipyard.ui import ShipyardUI
from module.ui.page import page_shipyard


class RewardShipyard(ShipyardUI):
    _shipyard_bp_rarity = 'PR'

    def _shipyard_buy(self, count):
        """Buy blueprints in the current enhancement stage.

        Args:
            count (int): Remaining purchase allowance.

        Returns:
            int: Unspent allowance after the confirmed purchase.
        """
        logger.hr('shipyard_buy')
        selected = self._shipyard_prepare(count)
        if not selected:
            return count
        self._shipyard_buy_confirm(selected, 'BP_BUY')
        if self._shipyard_bp_rarity == 'DR':
            self.config.ShipyardDr_LastRun = datetime.now().replace(microsecond=0)
        else:
            self.config.Shipyard_LastRun = datetime.now().replace(microsecond=0)
        return count - selected

    def _shipyard_use(self):
        """Spend owned blueprints before buying.

        Returns:
            bool: True if this stage can now use coins, False if capped or blueprints remain.
        """
        logger.hr('shipyard_use')
        owned = self._shipyard_get_bp_count()
        if not owned:
            return True
        stage = self._shipyard_get_append()
        selected = self._shipyard_prepare(owned)
        if not selected:
            return False
        self._shipyard_buy_confirm(selected, 'BP_USE')
        # The last owned BP can finish DEV and open FATE.
        return self._shipyard_buy_enter(stage) and self._shipyard_get_bp_count() == 0

    def shipyard_run(self, ship_name, count):
        """Select the configured ship, use its blueprints and buy up to count more."""
        if count <= 0 or ship_name == 'none':
            return False

        rarity, _ = SHIPYARD_SHIPS.get(ship_name, (None, None))
        if rarity != self._shipyard_bp_rarity:
            logger.warning(f'Unknown {self._shipyard_bp_rarity} shipyard target: {ship_name}')
            return False

        self.ui_ensure(page_shipyard)
        if not self.shipyard_set_focus(ship_name):
            return True

        if self._shipyard_buy_enter('DEV') and self._shipyard_use():
            count = self._shipyard_buy(count)
        if count and self._shipyard_buy_enter('FATE') and self._shipyard_use():
            self._shipyard_buy(count)

        return True

    def run(self):
        """
        Pages:
            in: Any page
            out: page_shipyard
        """
        if self.config.Shipyard_BuyAmount <= 0 and self.config.ShipyardDr_BuyAmount <= 0:
            self.config.Scheduler_Enable = False
            self.config.task_stop()

        if self.config.ShipyardDr_ShipName == self.config.Shipyard_ShipName == 'none':
            logger.warning('No shipyard target selected. Select a ship by name in the shipyard settings.')

        logger.hr('Shipyard DR', level=1)
        logger.attr('ShipyardDr_LastRun', self.config.ShipyardDr_LastRun)
        if self.config.ShipyardDr_LastRun > get_server_last_update('04:00'):
            logger.warning('Task Shipyard DR has already been run today, skip')
        else:
            self._shipyard_bp_rarity = 'DR'
            self.shipyard_run(ship_name=self.config.ShipyardDr_ShipName,
                              count=self.config.ShipyardDr_BuyAmount)

        logger.hr('Shipyard PR', level=1)
        logger.attr('Shipyard_LastRun', self.config.Shipyard_LastRun)
        if self.config.Shipyard_LastRun > get_server_last_update('04:00'):
            logger.warning('Task Shipyard PR has already been run today, stop')
            self.config.task_delay(server_update=True)
            self.config.task_stop()
        else:
            self._shipyard_bp_rarity = 'PR'
            self.shipyard_run(ship_name=self.config.Shipyard_ShipName,
                              count=self.config.Shipyard_BuyAmount)

        self.config.task_delay(server_update=True)
