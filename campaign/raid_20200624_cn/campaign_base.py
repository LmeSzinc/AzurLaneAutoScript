from module.raid.raid import LegacyRaid, RaidCounter
from ._page import page_raid_legacy


class CampaignBase(LegacyRaid):
    event_page = page_raid_legacy

    def raid_ocr(self):
        return RaidCounter(self.OCR_REMAIN, letter=(57, 52, 255), threshold=128)
