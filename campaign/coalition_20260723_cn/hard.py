from module.coalition.assets import HORROR_HARD
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[6003].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = HORROR_HARD
