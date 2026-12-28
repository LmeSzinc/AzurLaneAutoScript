from module.coalition.assets import DAL_AREA2, DAL_HARD
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[4012].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = DAL_AREA2
    DIFFICULTY = DAL_HARD
