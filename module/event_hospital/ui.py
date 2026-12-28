from campaign.coalition_20250327_cn.campaign_base import CampaignBase
from module.combat.assets import BATTLE_PREPARATION
from module.event_hospital.assets import HOSIPITAL_CLUE_CHECK, HOSIPITAL_GOTO_CLUE
from module.logger import logger
from module.ui.assets import BACK_ARROW


class HospitalUI(CampaignBase):
    def is_in_clue(self, interval=0):
        return self.appear(HOSIPITAL_CLUE_CHECK, offset=(20, 20), interval=interval)

    def handle_clue_exit(self):
        """Return to the investigation notebook after a sortie."""
        if self.handle_coalition_additional(exiting=True):
            return True
        if self.ui_page_appear(self.event_page, interval=2):
            logger.info(f'{self.event_page} -> {HOSIPITAL_GOTO_CLUE}')
            self.device.click(HOSIPITAL_GOTO_CLUE)
            return True
        if self.appear(BATTLE_PREPARATION, offset=(30, 20), interval=2):
            self.device.click(BACK_ARROW)
            return True
        if self.appear(self.fleet_preparation_button, offset=(30, 30), interval=2):
            self.device.click(self.fleet_preparation_exit)
            return True
        return False
