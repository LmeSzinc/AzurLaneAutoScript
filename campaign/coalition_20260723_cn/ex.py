from module.coalition.assets import HORROR_EX
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[6005].expedition_id
    COALITION_BATTLES = 5


class Campaign(CampaignBase):
    ENTRANCE = HORROR_EX
    fleet_buttons = None
