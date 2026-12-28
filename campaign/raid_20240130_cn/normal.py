from module.raid.assets import HUANCHANG_OCR_REMAIN_NORMAL, HUANCHANG_RAID_NORMAL
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = HUANCHANG_RAID_NORMAL
    OCR_REMAIN = HUANCHANG_OCR_REMAIN_NORMAL
