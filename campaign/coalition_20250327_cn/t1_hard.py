from module.coalition.assets import HOSPITAL_T1
from .campaign_base import CampaignBase, Config


class Campaign(CampaignBase):
    ENTRANCE = HOSPITAL_T1
    PERIOD = 'night'
