from module.ocr.ocr import Digit
from module.raid.assets import CHANGWU_OCR_REMAIN_EX, CHANGWU_RAID_EX
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = CHANGWU_RAID_EX
    OCR_REMAIN = CHANGWU_OCR_REMAIN_EX

    def raid_ocr(self):
        return Digit(self.OCR_REMAIN, letter=(255, 239, 215), threshold=128)
