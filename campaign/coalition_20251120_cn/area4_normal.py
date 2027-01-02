from module.coalition.assets import DAL_AREA4, DAL_NORMAL
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[4031].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = DAL_AREA4
    DIFFICULTY = DAL_NORMAL
