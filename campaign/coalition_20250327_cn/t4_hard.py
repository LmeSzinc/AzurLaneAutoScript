from module.coalition.assets import HOSPITAL_T4
from .campaign_base import CampaignBase, Config


class Campaign(CampaignBase):
    ENTRANCE = HOSPITAL_T4
    PERIOD = 'night'
