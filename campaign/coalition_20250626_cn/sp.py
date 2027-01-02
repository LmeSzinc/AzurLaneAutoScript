from module.coalition.assets import NEONCITY_SP
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[3004].expedition_id
    COALITION_BATTLES = 4


class Campaign(CampaignBase):
    ENTRANCE = NEONCITY_SP
    fleet_buttons = None
