from module.coalition.assets import (ACADEMY_MODE_BATTLE, ACADEMY_MODE_STORY, ACADEMY_PT_OCR, ACADEMY_SWITCH_MULTI,
                                     ACADEMY_SWITCH_SINGLE, ACEDEMY_FLEET_PREPARATION)
from module.coalition.coalition import CoalitionBase
from module.logger import logger
from module.ocr.ocr import Digit
from module.ui.switch import Switch
from ._page import page_little_academy, page_little_academy_menu


class AcademyPtOcr(Digit):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.alphabet += ':'

    def after_process(self, result):
        logger.attr(self.name, result)
        try:
            # 累计: 840
            result = result.rsplit(':')[1]
        except IndexError:
            pass
        return super().after_process(result)


class CampaignBase(CoalitionBase):
    event_page = page_little_academy
    fleet_preparation_button = ACEDEMY_FLEET_PREPARATION
    fleet_buttons = (ACADEMY_SWITCH_SINGLE, ACADEMY_SWITCH_MULTI)

    def ui_additional(self):
        if super().ui_additional():
            return True
        if page_little_academy_menu.parent is None and self.ui_page_appear(page_little_academy_menu, interval=5):
            self.device.click(page_little_academy_menu.links[page_little_academy])
            return True
        return False

    def coalition_ensure_mode(self, mode='battle'):
        mode_switch = Switch('CoalitionMode', is_selector=True, offset=(20, 20))
        mode_switch.add_state('story', ACADEMY_MODE_STORY)
        mode_switch.add_state('battle', ACADEMY_MODE_BATTLE)
        mode_switch.set(mode, main=self)

    def pt_ocr(self):
        return AcademyPtOcr(ACADEMY_PT_OCR, name='OCR_PT', letter=(255, 255, 255), threshold=128)
