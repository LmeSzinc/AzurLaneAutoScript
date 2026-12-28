from module.raid.assets import BIGSHOT_OCR_REMAIN_EASY, BIGSHOT_RAID_EASY
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = BIGSHOT_RAID_EASY
    OCR_REMAIN = BIGSHOT_OCR_REMAIN_EASY
