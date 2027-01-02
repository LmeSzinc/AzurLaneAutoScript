from module.ocr.ocr import Digit, DigitCounter
from module.raid.assets import IRIS_OCR_PT
from module.raid.raid import LegacyRaid, RaidCounter
from ._page import page_raid_legacy


class CampaignBase(LegacyRaid):
    event_page = page_raid_legacy

    def raid_ocr(self):
        # The EN and JP counters need extra padding before recognition.
        if self.config.SERVER == 'en':
            return RaidCounter(self.OCR_REMAIN, letter=(148, 138, 123), threshold=80, lang='cnocr')
        if self.config.SERVER == 'jp':
            return RaidCounter(self.OCR_REMAIN, letter=(148, 138, 123), threshold=128, lang='cnocr')
        return DigitCounter(self.OCR_REMAIN, letter=(148, 138, 123), threshold=128, lang='cnocr')

    def pt_ocr(self):
        return Digit(IRIS_OCR_PT, letter=(181, 178, 165), threshold=128)
