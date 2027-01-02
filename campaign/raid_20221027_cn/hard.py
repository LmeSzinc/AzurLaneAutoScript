from module.raid.assets import ALBION_OCR_REMAIN_HARD, ALBION_RAID_HARD
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = ALBION_RAID_HARD
    OCR_REMAIN = ALBION_OCR_REMAIN_HARD
