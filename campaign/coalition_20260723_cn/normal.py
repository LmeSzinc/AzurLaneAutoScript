from module.coalition.assets import HORROR_NORMAL
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[6002].expedition_id
    COALITION_BATTLES = 2


class Campaign(CampaignBase):
    ENTRANCE = HORROR_NORMAL
