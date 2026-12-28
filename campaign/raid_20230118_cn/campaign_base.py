from module.ocr.ocr import Digit, DigitCounter
from module.raid.assets import KUYBYSHEY_OCR_PT
from module.raid.raid import LegacyRaid
from ._page import page_raid_legacy


class CampaignBase(LegacyRaid):
    event_page = page_raid_legacy

    def raid_ocr(self):
        return DigitCounter(self.OCR_REMAIN, letter=(231, 239, 247), threshold=128)

    def pt_ocr(self):
        return Digit(KUYBYSHEY_OCR_PT, letter=(16, 24, 33), threshold=64)
