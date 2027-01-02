from module.raid.assets import ESSEX_OCR_REMAIN_HARD, ESSEX_RAID_HARD
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = ESSEX_RAID_HARD
    OCR_REMAIN = ESSEX_OCR_REMAIN_HARD
