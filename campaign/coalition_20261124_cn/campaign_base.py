from module.coalition.assets import (VERITAS_FLEET_PREPARATION, VERITAS_FROM_MAIN, VERITAS_MODE_BATTLE,
                                     VERITAS_MODE_STORY, VERITAS_PT_OCR, VERITAS_SWITCH_MULTI, VERITAS_SWITCH_SINGLE)
from module.coalition.coalition import CoalitionBase
from module.ocr.ocr import Digit
from module.ui.page import page_main
from module.ui.switch import Switch
from ._page import page_veritas, page_veritas_tw


class VeritasSwitch(Switch):
    def get(self, main):
        """
        Args:
            main (ModuleBase):

        Returns:
            str: state name or 'unknown'.
        """
        for data in self.state_list:
            if main.match_template_color(data['check_button'], offset=data['offset']):
                return data['state']

        return 'unknown'


class VeritasUI:
    @property
    def event_page(self):
        return page_veritas_tw if self.config.SERVER == 'tw' else page_veritas

    def ui_goto_event(self):
        if self.config.SERVER == 'tw':
            return super().ui_goto_event()
        return super().ui_goto_event(source=page_main)

    def event_button_appear(self, button):
        # On the classic UI the button itself moves with the capsule rerun.
        if button is VERITAS_FROM_MAIN:
            return self.appear(button, offset=(120, 20))
        return super().event_button_appear(button)

    def coalition_ensure_mode(self, mode='battle'):
        # VERITAS uses two separate mode buttons, click the target one to switch
        mode_switch = VeritasSwitch('CoalitionMode', is_selector=True, offset=(20, 20))
        mode_switch.add_state('story', VERITAS_MODE_STORY)
        mode_switch.add_state('battle', VERITAS_MODE_BATTLE)
        mode_switch.set(mode, main=self)


class CampaignBase(VeritasUI, CoalitionBase):
    fleet_preparation_button = VERITAS_FLEET_PREPARATION
    fleet_buttons = (VERITAS_SWITCH_SINGLE, VERITAS_SWITCH_MULTI)

    def pt_ocr(self):
        # The default model reads this thin font as 0.
        return Digit(VERITAS_PT_OCR, name='OCR_PT', lang='cnocr', letter=(255, 255, 255), threshold=128)
