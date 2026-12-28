from module.coalition.assets import FASHION_EX
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[5005].expedition_id
    COALITION_BATTLES = 5


class Campaign(CampaignBase):
    ENTRANCE = FASHION_EX
    fleet_buttons = None
