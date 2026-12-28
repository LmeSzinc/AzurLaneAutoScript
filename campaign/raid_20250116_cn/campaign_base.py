from module.ocr.ocr import Digit, DigitCounter
from module.raid.assets import CHIENWU_OCR_PT
from module.raid.raid import LegacyRaid
from ._page import page_raid_legacy


class CampaignBase(LegacyRaid):
    event_page = page_raid_legacy

    def raid_ocr(self):
        return DigitCounter(self.OCR_REMAIN, letter=(0, 0, 0), threshold=128)

    def pt_ocr(self):
        return Digit(CHIENWU_OCR_PT, letter=(255, 231, 231), threshold=128)
