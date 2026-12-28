from module.coalition.assets import ACADEMY_SP
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[2004].expedition_id
    COALITION_BATTLES = 4


class Campaign(CampaignBase):
    ENTRANCE = ACADEMY_SP
    fleet_buttons = None
