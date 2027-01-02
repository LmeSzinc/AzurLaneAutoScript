from module.raid.assets import BRISTOL_OCR_REMAIN_HARD, BRISTOL_RAID_HARD
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = BRISTOL_RAID_HARD
    OCR_REMAIN = BRISTOL_OCR_REMAIN_HARD
