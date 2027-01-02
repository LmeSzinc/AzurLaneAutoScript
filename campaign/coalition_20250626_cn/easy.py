from module.coalition.assets import NEONCITY_EASY
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[3001].expedition_id
    COALITION_BATTLES = 1


class Campaign(CampaignBase):
    ENTRANCE = NEONCITY_EASY
    fleet_buttons = None
