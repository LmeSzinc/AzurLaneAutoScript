from module.coalition.assets import (HORROR_FLEET_PREPARATION, HORROR_MODE_BATTLE, HORROR_MODE_STORY, HORROR_PT_OCR,
                                     HORROR_SWITCH_MULTI, HORROR_SWITCH_SINGLE)
from module.coalition.coalition import CoalitionBase
from module.ocr.ocr import Digit
from module.ui.switch import Switch
from ._page import page_horror


class HorrorSwitch(Switch):
    def handle_additional(self, main):
        if main.handle_story_skip():
            return True
        return super().handle_additional(main)


class CampaignBase(CoalitionBase):
    event_page = page_horror
    fleet_preparation_button = HORROR_FLEET_PREPARATION
    fleet_buttons = (HORROR_SWITCH_SINGLE, HORROR_SWITCH_MULTI)

    def coalition_ensure_mode(self, mode='battle'):
        # HORROR mode has appear animation so enlarge search area
        mode_switch = HorrorSwitch('CoalitionMode', offset=(50, 20))
        mode_switch.add_state('story', HORROR_MODE_STORY)
        mode_switch.add_state('battle', HORROR_MODE_BATTLE)
        mode_switch.set(mode, main=self)

    def pt_ocr(self):
        threshold = 256 if self.config.SERVER == 'en' else 221
        return Digit(HORROR_PT_OCR, name='OCR_PT', lang='cnocr', letter=(228, 230, 237), threshold=threshold)
