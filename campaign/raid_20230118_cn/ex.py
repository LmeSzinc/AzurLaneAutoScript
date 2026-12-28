from module.ocr.ocr import Digit
from module.raid.assets import KUYBYSHEY_OCR_REMAIN_EX, KUYBYSHEY_RAID_EX
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = KUYBYSHEY_RAID_EX
    OCR_REMAIN = KUYBYSHEY_OCR_REMAIN_EX

    def raid_ocr(self):
        return Digit(self.OCR_REMAIN, letter=(189, 203, 214), threshold=128)
