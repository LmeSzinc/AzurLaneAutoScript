from module.coalition.assets import HOSPITAL_T2
from .campaign_base import CampaignBase, Config


class Campaign(CampaignBase):
    ENTRANCE = HOSPITAL_T2
    PERIOD = 'night'
