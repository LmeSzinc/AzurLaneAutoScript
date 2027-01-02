from module.coalition.assets import NEONCITY_EX
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[3005].expedition_id
    COALITION_BATTLES = 5


class Campaign(CampaignBase):
    ENTRANCE = NEONCITY_EX
    fleet_buttons = None
