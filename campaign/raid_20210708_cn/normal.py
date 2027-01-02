from module.raid.assets import SURUGA_OCR_REMAIN_NORMAL, SURUGA_RAID_NORMAL
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = SURUGA_RAID_NORMAL
    OCR_REMAIN = SURUGA_OCR_REMAIN_NORMAL
