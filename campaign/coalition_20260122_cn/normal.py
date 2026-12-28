from module.coalition.assets import FASHION_NORMAL
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[5002].expedition_id
    COALITION_BATTLES = 2


class Campaign(CampaignBase):
    ENTRANCE = FASHION_NORMAL
