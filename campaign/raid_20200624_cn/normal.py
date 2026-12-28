from module.raid.assets import ESSEX_OCR_REMAIN_NORMAL, ESSEX_RAID_NORMAL
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = ESSEX_RAID_NORMAL
    OCR_REMAIN = ESSEX_OCR_REMAIN_NORMAL
