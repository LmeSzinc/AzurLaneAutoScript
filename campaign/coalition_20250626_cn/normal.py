from module.coalition.assets import NEONCITY_NORMAL
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[3002].expedition_id
    COALITION_BATTLES = 2


class Campaign(CampaignBase):
    ENTRANCE = NEONCITY_NORMAL
