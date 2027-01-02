import cv2
import numpy as np

from module.ocr.ocr import Digit
from module.raid.assets import HUANCHANG_OCR_PT
from module.raid.raid import LegacyRaid
from ._page import page_raid_legacy


class HuanChangCounter(Digit):
    """
    The limit on number of raid event "Spring Festive Fiasco" is vertical,
    Ocr numbers on the top half.
    """

    def ocr(self, image, direct_ocr=False):
        result = super().ocr(image, direct_ocr)
        return (result, 0, 15)


class HuanChangPtOcr(Digit):
    def pre_process(self, image):
        """
        Args:
            image (np.ndarray): Shape (height, width, channel)

        Returns:
            np.ndarray: Shape (height, width)
        """
        image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        image = cv2.threshold(image, 128, 255, cv2.THRESH_BINARY_INV)[1]
        count, cc, stats, _ = cv2.connectedComponentsWithStats(image)
        # Calculate connected area, greater than 60 is considered a number,
        # CN, JP background rightmost is connected but EN is not,
        # EN need judge both [0, -1] and [-1, -1]
        num_idx = [i for i in range(1, count) if
                   i != cc[0, -1] and i != cc[-1, -1] and stats[i, cv2.CC_STAT_AREA] > 60]
        # Numbers are white, need invert, so map number labels to 0 and the rest to 255
        lut = np.full(count, 255, np.uint8)
        lut[num_idx] = 0
        return lut[cc]


class CampaignBase(LegacyRaid):
    event_page = page_raid_legacy

    def raid_ocr(self):
        return HuanChangCounter(self.OCR_REMAIN, letter=(255, 255, 255), threshold=80)

    def pt_ocr(self):
        return HuanChangPtOcr(HUANCHANG_OCR_PT, letter=(23, 20, 6), threshold=128)
