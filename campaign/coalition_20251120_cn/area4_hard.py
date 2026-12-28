from module.coalition.assets import DAL_AREA4, DAL_HARD
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[4032].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = DAL_AREA4
    DIFFICULTY = DAL_HARD
