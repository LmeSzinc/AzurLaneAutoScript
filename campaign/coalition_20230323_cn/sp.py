from module.coalition.assets import FROSTFALL_SP
from .campaign_base import CampaignBase


class Config:
    # Preserve the original emotion estimate. Series 1004 lists four battles.
    COALITION_BATTLES = 1


class Campaign(CampaignBase):
    ENTRANCE = FROSTFALL_SP
    fleet_buttons = None
