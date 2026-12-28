from module.raid.assets import GORIZIA_OCR_REMAIN_HARD, GORIZIA_RAID_HARD
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = GORIZIA_RAID_HARD
    OCR_REMAIN = GORIZIA_OCR_REMAIN_HARD
