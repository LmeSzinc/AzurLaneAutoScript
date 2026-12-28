import numpy as np

from module.base.timer import Timer
from module.campaign.campaign_event import CampaignEvent
from module.combat.assets import BATTLE_PREPARATION
from module.logger import logger
from module.map.map_operation import MapOperation
from module.ocr.ocr import DigitCounter
from module.raid.assets import RAID_FLEET_PREPARATION, RAID_REWARDS, TICKET_USE_CANCEL, TICKET_USE_CONFIRM
from module.raid.combat import RaidCombat
from module.ui.page import page_main


class RaidCounter(DigitCounter):
    def pre_process(self, image):
        image = super().pre_process(image)
        image = np.pad(image, ((2, 2), (0, 0)), mode='constant', constant_values=255)
        return image

    def after_process(self, result):
        # Restore the missing separator in readings like "915/" and "1515".
        result = super().after_process(result).strip('/')
        if result.isdigit() and len(result) > 2 and result.endswith('15'):
            result = f'{result[:-2]}/15'
        return result


class Raid(MapOperation, RaidCombat, CampaignEvent):
    def pt_ocr(self):
        # Early raids do not display PT.
        return None

    def combat_preparation(self, balance_hp=False, emotion_reduce=False, auto='combat_auto', fleet_index=1):
        """
        Args:
            balance_hp (bool):
            emotion_reduce (bool):
            auto (bool):
            fleet_index (int):
        """
        logger.info('Combat preparation.')

        for _ in self.loop():
            if self.appear(BATTLE_PREPARATION, offset=(30, 20)):
                if self.handle_combat_automation_set(auto=auto == 'combat_auto'):
                    continue
            if self.handle_raid_ticket_use():
                continue
            if self.handle_retirement():
                continue
            if self.handle_combat_low_emotion():
                continue
            if self.appear_then_click(BATTLE_PREPARATION, offset=(30, 20), interval=2):
                continue
            if self.handle_combat_automation_confirm():
                continue
            if self.handle_story_skip():
                continue

            # End
            pause = self.is_combat_executing()
            if pause:
                logger.attr('BattleUI', pause)
                if emotion_reduce:
                    self.emotion.reduce(fleet_index)
                break

    def handle_raid_ticket_use(self):
        """
        Returns:
            bool: If clicked.
        """
        if self.appear(TICKET_USE_CONFIRM, offset=(30, 30), interval=1):
            if self.config.Raid_UseTicket:
                self.device.click(TICKET_USE_CONFIRM)
            else:
                self.device.click(TICKET_USE_CANCEL)
            return True

        return False

    def raid_enter(self, skip_first_screenshot=True):
        """
        Args:
            skip_first_screenshot:

        Pages:
            in: page_raid
            out: BATTLE_PREPARATION
        """
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            if self.appear_then_click(self.ENTRANCE, offset=(10, 10), interval=5):
                continue
            if self.appear_then_click(RAID_FLEET_PREPARATION, offset=(20, 20), interval=5):
                continue

            # End
            if self.combat_appear():
                break

    def raid_expected_end(self):
        if self.appear_then_click(RAID_REWARDS, offset=(30, 30), interval=3):
            return False
        return self.ui_page_appear(self.event_page, offset=(30, 30))

    def run(self):
        """Run one raid and return to the stage selection screen."""
        logger.hr('Raid Execute')
        self.emotion.check_reduce(1)
        self.raid_enter()

        backup = None
        if self.config.Campaign_Name == 'ex':
            backup = self.config.temporary(
                Submarine_Fleet=1,
                Submarine_Mode='every_combat'
            )
        try:
            self.combat(balance_hp=False, expected_end=self.raid_expected_end)
        finally:
            if backup is not None:
                backup.recover()

        logger.hr('Raid End')
        return True

    def get_event_pt(self):
        """
        Returns:
            int: Raid PT, 0 if raid event is not supported

        Pages:
            in: page_raid
        """
        skip_first_screenshot = True
        ocr = self.pt_ocr()
        if ocr is not None:
            # PT slides in with the stage buttons.
            self.wait_until_appear(self.ENTRANCE, offset=(10, 10), skip_first_screenshot=True)
            timeout = Timer(1.5, count=5).start()
            # 70000 seems to be a default value, wait
            while 1:
                if skip_first_screenshot:
                    skip_first_screenshot = False
                else:
                    self.device.screenshot()

                pt = ocr.ocr(self.device.image)
                if timeout.reached():
                    logger.warning('Wait PT timeout, assume it is')
                    return pt
                if pt in [70000, 70001]:
                    continue
                else:
                    return pt
        else:
            logger.info(f'Raid {self.config.Campaign_Event} does not support PT ocr, skip')
            return 0


class LegacyRaid(Raid):
    """Raids with a dedicated main screen shortcut."""

    def ui_goto_event(self):
        return super().ui_goto_event(source=page_main)
