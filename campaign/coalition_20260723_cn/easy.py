from module.coalition.assets import HORROR_EASY
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[6001].expedition_id
    COALITION_BATTLES = 1


class Campaign(CampaignBase):
    ENTRANCE = HORROR_EASY
    fleet_buttons = None
