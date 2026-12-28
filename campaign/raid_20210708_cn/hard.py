from module.raid.assets import SURUGA_OCR_REMAIN_HARD, SURUGA_RAID_HARD
from .campaign_base import CampaignBase


class Campaign(CampaignBase):
    ENTRANCE = SURUGA_RAID_HARD
    OCR_REMAIN = SURUGA_OCR_REMAIN_HARD
