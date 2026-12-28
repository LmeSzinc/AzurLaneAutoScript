from module.coalition.assets import DAL_AREA1, DAL_HARD
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[4002].expedition_id
    COALITION_BATTLES = 2


class Campaign(CampaignBase):
    ENTRANCE = DAL_AREA1
    DIFFICULTY = DAL_HARD
