import cv2

from module.base.utils import color_mask, image_size
from module.ocr.ocr import Digit
from module.raid.assets import BIGSHOT_OCR_PT
from module.raid.raid import Raid, RaidCounter
from ._page import page_raid


class BigshotPtOcr(Digit):
    def pre_process(self, image):
        """
        remove white background at upper-left and bottom-left
        """
        # create white background mask
        mask = color_mask(image, (240, 252, 233), threshold=75)
        # flood-fill upper-left and bottom-left to 128
        width, height = image_size(image)
        fill_color = 128
        if mask[0, 0] == 255:
            cv2.floodFill(mask, mask=None, seedPoint=(0, 0), newVal=fill_color, flags=8)
        if mask[height - 1, 0] == 255:
            cv2.floodFill(mask, mask=None, seedPoint=(0, height - 1), newVal=fill_color, flags=8)
        # extract flood-fill area
        cv2.inRange(mask, fill_color, fill_color, dst=mask)
        cv2.bitwise_not(mask, dst=mask)
        # apply to image
        image = cv2.bitwise_and(image, image, mask=mask)
        return super().pre_process(image)


class CampaignBase(Raid):
    event_page = page_raid

    def raid_ocr(self):
        return RaidCounter(self.OCR_REMAIN, letter=(58, 60, 65), threshold=128)

    def pt_ocr(self):
        return BigshotPtOcr(BIGSHOT_OCR_PT, letter=(255, 247, 236), threshold=128)
