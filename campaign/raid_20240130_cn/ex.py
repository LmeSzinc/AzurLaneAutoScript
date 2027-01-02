from module.ocr.ocr import Digit
from module.raid.assets import HUANCHANG_OCR_REMAIN_EX, HUANCHANG_RAID_EX
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = HUANCHANG_RAID_EX
    OCR_REMAIN = HUANCHANG_OCR_REMAIN_EX

    def raid_ocr(self):
        return Digit(self.OCR_REMAIN, letter=(255, 255, 255), threshold=180)
