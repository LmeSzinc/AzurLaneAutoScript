from module.coalition.assets import (DAL_DIFFICULTY_EXIT, DAL_FLEET_PREPARATION, DAL_PT_OCR, DAL_SWITCH_MULTI,
                                     DAL_SWITCH_SINGLE)
from module.coalition.coalition import CoalitionBase
from module.logger import logger
from module.ocr.ocr import Digit
from ._page import page_coalition_legacy


class DALPtOcr(Digit):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.alphabet += 'X'

    def after_process(self, result):
        logger.attr(self.name, result)
        try:
            # X9100
            result = result.rsplit('X')[1]
        except IndexError:
            pass
        return super().after_process(result)


class CampaignBase(CoalitionBase):
    event_page = page_coalition_legacy
    fleet_preparation_button = DAL_FLEET_PREPARATION
    fleet_buttons = (DAL_SWITCH_SINGLE, DAL_SWITCH_MULTI)

    def coalition_ensure_mode(self, mode='battle'):
        # DAL goes straight to area selection.
        return

    def handle_coalition_additional(self, exiting=False):
        if exiting:
            return self.appear_then_click(DAL_DIFFICULTY_EXIT, offset=(20, 20), interval=3)
        if self.appear(DAL_DIFFICULTY_EXIT, offset=(20, 20), interval=5):
            self.device.click(self.DIFFICULTY)
            return True
        return False

    def pt_ocr(self):
        return DALPtOcr(DAL_PT_OCR, name='OCR_PT', letter=(255, 213, 69), threshold=128)
