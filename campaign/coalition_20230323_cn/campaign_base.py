from module.coalition.assets import (FROSTFALL_FLEET_PREPARATION, FROSTFALL_MODE_BATTLE, FROSTFALL_MODE_STORY,
                                     FROSTFALL_OCR_PT, FROSTFALL_SWITCH_MULTI, FROSTFALL_SWITCH_SINGLE)
from module.coalition.coalition import CoalitionBase
from module.ocr.ocr import Digit
from module.ui.switch import Switch
from ._page import page_coalition_legacy


class CampaignBase(CoalitionBase):
    event_page = page_coalition_legacy
    fleet_preparation_button = FROSTFALL_FLEET_PREPARATION
    fleet_buttons = (FROSTFALL_SWITCH_SINGLE, FROSTFALL_SWITCH_MULTI)

    def coalition_ensure_mode(self, mode='battle'):
        mode_switch = Switch('CoalitionMode', offset=(20, 20))
        # The TW rerun uses the opposite labels for the same states.
        if self.config.SERVER == 'tw':
            mode_switch.add_state('story', FROSTFALL_MODE_BATTLE)
            mode_switch.add_state('battle', FROSTFALL_MODE_STORY)
        else:
            mode_switch.add_state('story', FROSTFALL_MODE_STORY)
            mode_switch.add_state('battle', FROSTFALL_MODE_BATTLE)
        mode_switch.set(mode, main=self)

    def pt_ocr(self):
        return Digit(FROSTFALL_OCR_PT, name='OCR_PT', letter=(198, 158, 82), threshold=128)
