from module.coalition.assets import VERITAS_EX
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[7005].expedition_id
    COALITION_BATTLES = 5


class Campaign(CampaignBase):
    ENTRANCE = VERITAS_EX
    fleet_buttons = None
