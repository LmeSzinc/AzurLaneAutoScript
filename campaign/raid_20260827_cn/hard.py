from module.raid.assets import BIGSHOT_OCR_REMAIN_HARD, BIGSHOT_RAID_HARD
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = BIGSHOT_RAID_HARD
    OCR_REMAIN = BIGSHOT_OCR_REMAIN_HARD
