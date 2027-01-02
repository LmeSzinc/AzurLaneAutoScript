from module.coalition.assets import VERITAS_NORMAL
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[7002].expedition_id
    COALITION_BATTLES = 2


class Campaign(CampaignBase):
    ENTRANCE = VERITAS_NORMAL
