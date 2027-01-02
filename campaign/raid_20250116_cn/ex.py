from module.ocr.ocr import Digit
from module.raid.assets import CHIENWU_OCR_REMAIN_EX, CHIENWU_RAID_EX
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = CHIENWU_RAID_EX
    OCR_REMAIN = CHIENWU_OCR_REMAIN_EX

    def raid_ocr(self):
        return Digit(self.OCR_REMAIN, letter=(247, 223, 222), threshold=128)
