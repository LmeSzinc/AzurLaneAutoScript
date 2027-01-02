from module.coalition.assets import DAL_AREA5, DAL_NORMAL
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[4041].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = DAL_AREA5
    DIFFICULTY = DAL_NORMAL
