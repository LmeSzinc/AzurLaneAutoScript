from module.coalition.assets import ACADEMY_HARD
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[2003].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = ACADEMY_HARD
