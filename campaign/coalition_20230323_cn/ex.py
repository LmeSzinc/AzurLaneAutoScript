from module.coalition.assets import FROSTFALL_EX
from .campaign_base import CampaignBase


class Config:
    # Preserve the original emotion estimate. Series 1005 lists five battles.
    COALITION_BATTLES = 1


class Campaign(CampaignBase):
    ENTRANCE = FROSTFALL_EX
    fleet_buttons = None
