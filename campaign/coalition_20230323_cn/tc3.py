from module.coalition.assets import FROSTFALL_TC3
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[1003].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = FROSTFALL_TC3
