from module.coalition.assets import VERITAS_HARD
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[7003].expedition_id
    COALITION_BATTLES = 3


class Campaign(CampaignBase):
    ENTRANCE = VERITAS_HARD
