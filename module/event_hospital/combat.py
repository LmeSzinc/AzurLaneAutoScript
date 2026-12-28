from module.base.timer import Timer
from module.event_hospital.ui import HospitalUI
from module.logger import logger
from module.map.assets import (FLEET_1_ADVICE, FLEET_1_BAR, FLEET_1_CHOOSE, FLEET_1_CLEAR,
                               FLEET_1_HARD_SATIESFIED, FLEET_1_IN_USE)
from module.map.map_fleet_preparation import FleetOperator


class HospitalCombat(HospitalUI):
    def handle_fleet_preparation(self):
        """Notebook investigations can use a recommended fleet."""
        fleet_1 = FleetOperator(
            choose=FLEET_1_CHOOSE, advice=FLEET_1_ADVICE, bar=FLEET_1_BAR, clear=FLEET_1_CLEAR,
            in_use=FLEET_1_IN_USE, hard_satisfied=FLEET_1_HARD_SATIESFIED, main=self)
        if not fleet_1.in_use():
            logger.info('Recommend fleet')
            fleet_1.recommend()

    in_clue_confirm = Timer(0.5, count=2)

    def hospital_expected_end(self):
        """
        Returns:
            bool: If combat ended
        """
        if self.handle_clue_exit():
            return False
        if self.is_in_clue():
            self.in_clue_confirm.start()
            if self.in_clue_confirm.reached():
                return True
        else:
            self.in_clue_confirm.reset()
        return False
