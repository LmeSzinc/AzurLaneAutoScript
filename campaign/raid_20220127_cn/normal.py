from module.raid.assets import BRISTOL_OCR_REMAIN_NORMAL, BRISTOL_RAID_NORMAL
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = BRISTOL_RAID_NORMAL
    OCR_REMAIN = BRISTOL_OCR_REMAIN_NORMAL
