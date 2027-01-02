from module.coalition.assets import (FASHION_MODE_BATTLE, FASHION_MODE_STORY, FASHION_PT_OCR, FASHION_SWITCH_MULTI,
                                     FASHION_SWITCH_SINGLE, NEONCITY_FLEET_PREPARATION, NEONCITY_PREPARATION_EXIT)
from module.coalition.coalition import CoalitionBase
from module.ocr.ocr import Digit
from module.ui.switch import Switch
from ._page import page_fashion


class CampaignBase(CoalitionBase):
    event_page = page_fashion
    # Reuses the Neon City button with a (-12, -12) offset.
    fleet_preparation_button = NEONCITY_FLEET_PREPARATION
    fleet_preparation_exit = NEONCITY_PREPARATION_EXIT
    fleet_buttons = (FASHION_SWITCH_SINGLE, FASHION_SWITCH_MULTI)

    def coalition_ensure_mode(self, mode='battle'):
        mode_switch = Switch('CoalitionMode', offset=(20, 20))
        mode_switch.add_state('story', FASHION_MODE_STORY)
        mode_switch.add_state('battle', FASHION_MODE_BATTLE)
        mode_switch.set(mode, main=self)

    def pt_ocr(self):
        return Digit(FASHION_PT_OCR, name='OCR_PT', letter=(41, 40, 40), threshold=128)
