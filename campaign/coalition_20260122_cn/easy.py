from module.coalition.assets import FASHION_EASY
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[5001].expedition_id
    COALITION_BATTLES = 1


class Campaign(CampaignBase):
    ENTRANCE = FASHION_EASY
    fleet_buttons = None
