from module.coalition.assets import HORROR_SP
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[6004].expedition_id
    COALITION_BATTLES = 4


class Campaign(CampaignBase):
    ENTRANCE = HORROR_SP
    fleet_buttons = None
