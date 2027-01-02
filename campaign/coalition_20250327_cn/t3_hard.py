from module.coalition.assets import HOSPITAL_T3
from .campaign_base import CampaignBase, Config


class Campaign(CampaignBase):
    ENTRANCE = HOSPITAL_T3
    PERIOD = 'night'
