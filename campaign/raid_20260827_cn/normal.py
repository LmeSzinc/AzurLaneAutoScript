from module.raid.assets import BIGSHOT_OCR_REMAIN_NORMAL, BIGSHOT_RAID_NORMAL
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = BIGSHOT_RAID_NORMAL
    OCR_REMAIN = BIGSHOT_OCR_REMAIN_NORMAL
