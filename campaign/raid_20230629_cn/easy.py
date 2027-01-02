from module.raid.assets import GORIZIA_OCR_REMAIN_EASY, GORIZIA_RAID_EASY
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = GORIZIA_RAID_EASY
    OCR_REMAIN = GORIZIA_OCR_REMAIN_EASY
