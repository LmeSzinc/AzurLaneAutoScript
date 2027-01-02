from module.coalition.assets import DAL_AREA6, DAL_NORMAL
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[4051].expedition_id
    COALITION_BATTLES = 4


class Campaign(CampaignBase):
    ENTRANCE = DAL_AREA6
    DIFFICULTY = DAL_NORMAL
