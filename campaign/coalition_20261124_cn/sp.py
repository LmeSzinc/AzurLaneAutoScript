from module.coalition.assets import VERITAS_SP
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[7004].expedition_id
    COALITION_BATTLES = 4


class Campaign(CampaignBase):
    ENTRANCE = VERITAS_SP
    fleet_buttons = None
