from module.raid.assets import IRIS_OCR_REMAIN_NORMAL, IRIS_RAID_NORMAL
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = IRIS_RAID_NORMAL
    OCR_REMAIN = IRIS_OCR_REMAIN_NORMAL
