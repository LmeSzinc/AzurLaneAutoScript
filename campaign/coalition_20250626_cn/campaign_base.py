from module.coalition.assets import (NEONCITY_FLEET_PREPARATION, NEONCITY_MODE_BATTLE, NEONCITY_MODE_STORY,
                                     NEONCITY_PREPARATION_EXIT, NEONCITY_PT_OCR, NEONCITY_SWITCH_MULTI,
                                     NEONCITY_SWITCH_SINGLE)
from module.coalition.coalition import CoalitionBase
from module.ocr.ocr import Digit
from module.ui.switch import Switch
from ._page import page_neoncity


class NeoncitySwitch(Switch):
    def get(self, main):
        # check if having red text
        for data in self.state_list:
            if main.image_color_count(data['check_button'], color=(123, 41, 41), threshold=30, count=100):
                return data['state']

        return 'unknown'


class CampaignBase(CoalitionBase):
    event_page = page_neoncity
    fleet_preparation_button = NEONCITY_FLEET_PREPARATION
    fleet_preparation_exit = NEONCITY_PREPARATION_EXIT
    fleet_buttons = (NEONCITY_SWITCH_SINGLE, NEONCITY_SWITCH_MULTI)

    def coalition_ensure_mode(self, mode='battle'):
        mode_switch = NeoncitySwitch('CoalitionMode', offset=(20, 20))
        mode_switch.add_state('story', NEONCITY_MODE_STORY)
        mode_switch.add_state('battle', NEONCITY_MODE_BATTLE)
        mode_switch.set(mode, main=self)

    def pt_ocr(self):
        return Digit(NEONCITY_PT_OCR, name='OCR_PT', lang='cnocr', letter=(208, 208, 208), threshold=128)
