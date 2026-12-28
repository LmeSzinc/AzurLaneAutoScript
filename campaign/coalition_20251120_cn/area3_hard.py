from module.coalition.assets import DAL_AREA3, DAL_HARD
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[4022].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = DAL_AREA3
    DIFFICULTY = DAL_HARD
