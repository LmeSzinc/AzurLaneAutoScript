from module.raid.assets import HUANCHANG_OCR_REMAIN_HARD, HUANCHANG_RAID_HARD
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = HUANCHANG_RAID_HARD
    OCR_REMAIN = HUANCHANG_OCR_REMAIN_HARD
