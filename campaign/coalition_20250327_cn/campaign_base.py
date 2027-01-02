from module.coalition.assets import (BOSS_SINGLE_PREPARATION_EXIT, EMPTY_FLAGSHIP, EMPTY_VANGUARD,
                                     HOSPITAL_BATTLE_EXIT, HOSPITAL_BATTLE_PREPARE, HOSPITAL_DUSK, HOSPITAL_GET_CLUE,
                                     HOSPITAL_GET_CLUE_TEXT, HOSPITAL_NIGHT, HOSPITAL_NOON, HOSPITAL_PT_OCR)
from module.coalition.coalition import CoalitionBase
from module.exception import RequestHumanTakeover
from module.logger import logger
from module.ocr.ocr import Digit
from module.raid.assets import RAID_FLEET_PREPARATION
from module.ui.switch import Switch
from ._page import page_hospital

HOSPITAL_PERIOD = Switch('HospitalPeriod', is_selector=True)
HOSPITAL_PERIOD.add_state('noon', HOSPITAL_NOON)
HOSPITAL_PERIOD.add_state('dusk', HOSPITAL_DUSK)
HOSPITAL_PERIOD.add_state('night', HOSPITAL_NIGHT)


class Config:
    COALITION_BATTLES = 1


class CampaignBase(CoalitionBase):
    event_page = page_hospital
    fleet_preparation_button = RAID_FLEET_PREPARATION
    fleet_preparation_exit = BOSS_SINGLE_PREPARATION_EXIT
    PERIOD = None

    def in_coalition(self):
        # The back button is visible before the map has finished loading.
        return super().in_coalition() and HOSPITAL_PERIOD.appear(main=self)

    def coalition_ensure_mode(self, mode='battle'):
        for _ in self.loop(timeout=10):
            if self.in_coalition():
                # ESP opens the same stage in all three periods.
                if self.PERIOD:
                    HOSPITAL_PERIOD.set(self.PERIOD, main=self)
                return
            if self.handle_coalition_additional(exiting=True):
                continue
            self.handle_story_skip()

        logger.warning('Hospital map did not finish loading')
        self.config.task_delay(success=False)
        self.config.task_stop()

    def pt_ocr(self):
        return Digit(HOSPITAL_PT_OCR, name='OCR_PT', letter=(255, 255, 255), threshold=128)

    def empty_fleet_slots(self):
        # BossSingle uses a single row for both the main fleet and the vanguard.
        return (self.appear(EMPTY_FLAGSHIP, offset=(145, -74, 195, -34)),
                self.appear(EMPTY_VANGUARD, offset=(192, -74, 242, -34)))

    def handle_fleet_preparation(self):
        if any(self.empty_fleet_slots()):
            logger.critical('Please prepare the fleet for this stage before running coalition battles')
            raise RequestHumanTakeover
        return False

    def handle_get_clue(self):
        if self.appear_then_click(HOSPITAL_GET_CLUE, offset=(20, 20), interval=1):
            return True
        if self.appear(HOSPITAL_GET_CLUE_TEXT, offset=(20, 20), interval=1):
            self.device.click(HOSPITAL_GET_CLUE)
            return True
        return False

    def handle_coalition_additional(self, exiting=False):
        if self.handle_get_clue():
            return True
        # Keep the strategies saved by the player for this stage.
        button = HOSPITAL_BATTLE_EXIT if exiting else HOSPITAL_BATTLE_PREPARE
        return self.appear_then_click(button, offset=(20, 20), interval=2)

    def hospital_expected_end(self):
        if self.handle_coalition_additional(exiting=True):
            return False
        return self.in_coalition()

    def coalition_combat(self):
        self.combat(balance_hp=False, expected_end=self.hospital_expected_end)
