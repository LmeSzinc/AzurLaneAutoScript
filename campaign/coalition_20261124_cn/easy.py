from module.coalition.assets import VERITAS_EASY
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[7001].expedition_id
    COALITION_BATTLES = 1


class Campaign(CampaignBase):
    ENTRANCE = VERITAS_EASY
    fleet_buttons = None
