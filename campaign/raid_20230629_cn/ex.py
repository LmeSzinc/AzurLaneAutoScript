from module.ocr.ocr import Digit
from module.raid.assets import GORIZIA_OCR_REMAIN_EX, GORIZIA_RAID_EX
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = GORIZIA_RAID_EX
    OCR_REMAIN = GORIZIA_OCR_REMAIN_EX

    def raid_ocr(self):
        return Digit(self.OCR_REMAIN, letter=(198, 223, 140), threshold=128)
