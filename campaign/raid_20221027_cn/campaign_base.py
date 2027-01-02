from module.ocr.ocr import Digit, DigitCounter
from module.raid.assets import ALBION_OCR_PT
from module.raid.raid import LegacyRaid
from ._page import page_raid_legacy


class CampaignBase(LegacyRaid):
    event_page = page_raid_legacy

    def raid_ocr(self):
        return DigitCounter(self.OCR_REMAIN, letter=(99, 73, 57), threshold=128)

    def pt_ocr(self):
        return Digit(ALBION_OCR_PT, letter=(23, 20, 9), threshold=128)
