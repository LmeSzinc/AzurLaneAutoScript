from module.ocr.ocr import Digit
from module.raid.assets import BIGSHOT_OCR_REMAIN_EX, BIGSHOT_RAID_EX
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = BIGSHOT_RAID_EX
    OCR_REMAIN = BIGSHOT_OCR_REMAIN_EX

    def raid_ocr(self):
        # EX shows the number of tickets instead of a daily counter.
        return Digit(self.OCR_REMAIN, letter=(198, 220, 136), threshold=128)
