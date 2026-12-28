from module.raid.assets import IRIS_OCR_REMAIN_HARD, IRIS_RAID_HARD
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = IRIS_RAID_HARD
    OCR_REMAIN = IRIS_OCR_REMAIN_HARD
