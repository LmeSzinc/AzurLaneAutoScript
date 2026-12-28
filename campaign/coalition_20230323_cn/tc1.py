from module.coalition.assets import FROSTFALL_TC1
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[1001].expedition_id
    COALITION_BATTLES = 1


class Campaign(CampaignBase):
    ENTRANCE = FROSTFALL_TC1
    fleet_buttons = None
