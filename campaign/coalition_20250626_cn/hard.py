from module.coalition.assets import NEONCITY_HARD
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[3003].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = NEONCITY_HARD
