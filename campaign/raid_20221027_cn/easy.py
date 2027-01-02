from module.raid.assets import ALBION_OCR_REMAIN_EASY, ALBION_RAID_EASY
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = ALBION_RAID_EASY
    OCR_REMAIN = ALBION_OCR_REMAIN_EASY
