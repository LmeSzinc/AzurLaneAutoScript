from module.ocr.ocr import Digit
from module.raid.assets import CHANGWU_OCR_PT
from module.raid.raid import Raid, RaidCounter
from ._page import page_raid_menu


class CampaignBase(Raid):
    event_page = page_raid_menu

    def raid_ocr(self):
        return RaidCounter(self.OCR_REMAIN, letter=(154, 148, 133), threshold=128, lang='cnocr')

    def pt_ocr(self):
        return Digit(CHANGWU_OCR_PT, letter=(255, 239, 215), threshold=128)
