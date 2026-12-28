from module.coalition.assets import ACADEMY_NORMAL
from .campaign_base import CampaignBase


class Config:
    # activity_series_enemy[2002].expedition_id
    COALITION_BATTLES = 2


class Campaign(CampaignBase):
    ENTRANCE = ACADEMY_NORMAL
