from module.raid.assets import GORIZIA_OCR_REMAIN_NORMAL, GORIZIA_RAID_NORMAL
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = GORIZIA_RAID_NORMAL
    OCR_REMAIN = GORIZIA_OCR_REMAIN_NORMAL
