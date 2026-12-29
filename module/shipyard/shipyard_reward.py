from datetime import datetime

from module.config.utils import get_server_last_update
from module.logger import logger
from module.shipyard.portrait import SHIPYARD_PORTRAITS
from module.shipyard.ui import ShipyardUI
from module.ui.page import page_shipyard


class RewardShipyard(ShipyardUI):
    _shipyard_bp_rarity = 'PR'

    def _shipyard_buy(self, portrait, count):
        """
        Buy up to the configured number of BPs
        Supports buying in both DEV and FATE

        Args:
            portrait (ShipyardPortrait): Target ship
            count (int): Total to buy
        """
        logger.hr('shipyard_buy')
        while count > 0:
            if not self._shipyard_buy_enter(portrait):
                break

            # The client caps the selection by balance, today's discounts and enhancement progress.
            selected = self._shipyard_prepare(portrait, count)
            if not selected:
                break
            if not self._shipyard_buy_confirm(portrait, 'BP_BUY'):
                break

            count -= selected
            if self._shipyard_bp_rarity == 'DR':
                self.config.ShipyardDr_LastRun = datetime.now().replace(microsecond=0)
            else:
                self.config.Shipyard_LastRun = datetime.now().replace(microsecond=0)

    def _shipyard_use(self, portrait):
        """Spend existing BPs first. Only proceed to buying after they run out."""
        logger.hr('shipyard_use')
        while True:
            button = self._shipyard_buy_enter(portrait)
            if not button:
                return False

            count = self._shipyard_get_bp_count(button)
            if count <= 0:
                return count == 0
            if not self._shipyard_prepare(portrait, count):
                return False
            if not self._shipyard_buy_confirm(portrait, 'BP_USE'):
                return False

    def shipyard_run(self, ship_name, count):
        """Select the configured ship, use its blueprints and buy up to count more."""
        if count <= 0 or ship_name == 'none':
            return False

        portrait = SHIPYARD_PORTRAITS.get((self._shipyard_bp_rarity, ship_name))
        if portrait is None:
            logger.warning(f'Unknown {self._shipyard_bp_rarity} shipyard target: {ship_name}')
            return False

        self.ui_ensure(page_shipyard)
        if self.shipyard_set_focus(portrait) and self._shipyard_use(portrait):
            self._shipyard_buy(portrait, count)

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
