from module.raid.assets import ESSEX_OCR_REMAIN_EASY, ESSEX_RAID_EASY
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = ESSEX_RAID_EASY
    OCR_REMAIN = ESSEX_OCR_REMAIN_EASY
