from module.coalition.assets import FROSTFALL_TC2
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[1002].expedition_id
    COALITION_BATTLES = 2


class Campaign(CampaignBase):
    ENTRANCE = FROSTFALL_TC2
