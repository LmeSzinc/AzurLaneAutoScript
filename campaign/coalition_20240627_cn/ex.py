from module.coalition.assets import ACADEMY_EX
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[2005].expedition_id
    COALITION_BATTLES = 5


class Campaign(CampaignBase):
    ENTRANCE = ACADEMY_EX
    fleet_buttons = None
