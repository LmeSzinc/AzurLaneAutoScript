from module.coalition.assets import FASHION_HARD
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[5003].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = FASHION_HARD
