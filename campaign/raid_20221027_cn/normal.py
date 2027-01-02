from module.raid.assets import ALBION_OCR_REMAIN_NORMAL, ALBION_RAID_NORMAL
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = ALBION_RAID_NORMAL
    OCR_REMAIN = ALBION_OCR_REMAIN_NORMAL
