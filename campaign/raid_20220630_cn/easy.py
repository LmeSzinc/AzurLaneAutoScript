from module.raid.assets import IRIS_OCR_REMAIN_EASY, IRIS_RAID_EASY
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = IRIS_RAID_EASY
    OCR_REMAIN = IRIS_OCR_REMAIN_EASY
