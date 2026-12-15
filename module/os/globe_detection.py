import time

import cv2
import numpy as np

from module.base.utils import float2str, load_image
from module.config.config import AzurLaneConfig
from module.logger import logger
from module.map_detection.homography import Homography
from module.map_detection.perspective import Perspective
from module.map_detection.utils import perspective_transform

GLOBE_MAP = './assets/map_detection/os_globe_map.png'
# WSAtlas.spriteBaseSize in Lua, scaled to the rectified atlas.
GLOBE_MAP_SCALE = 1.25
GLOBE_MAP_SHAPE = (round(2048 * GLOBE_MAP_SCALE), round(1347 * GLOBE_MAP_SCALE))


class GlobeDetection:
    """
    Detect globe map in Operation Siren.

    Examples:
        globe = GlobeDetection(AzurLaneConfig('template'))
        globe.load(image)

    Logs:
                  globe_center: (1305, 325)
        0.062s      similarity: 0.354
    """
    # Atlas pixels per screen pixel at the camera center.
    MAP_SCALE = 1.0713
    PITCH = np.deg2rad(60)
    HORIZON_DISTANCE = 1080.  # screen center to vanishing line, in pixels

    globe = None
    center_loca: tuple

    def __init__(self, config):
        """
        Args:
            config (AzurLaneConfig):
        """
        self.config = config
        self.perspective = Perspective(config)
        self.homography = Homography(config)

    def load_globe_map(self):
        """
        Call this method before doing anything.
        """
        if self.homography.homo_loaded:
            return False

        logger.info('Loading OS globe map')

        # Binary borders extracted from the world/map/map_line sprite.
        image = load_image(GLOBE_MAP)
        pad = self.config.OS_GLOBE_IMAGE_PAD
        image = np.pad(image, ((pad, pad), (pad, pad)), mode='constant', constant_values=0)
        image = cv2.resize(image, None, fx=self.config.OS_GLOBE_IMAGE_RESIZE, fy=self.config.OS_GLOBE_IMAGE_RESIZE)
        self.globe = image

        self.homography.set_matrix(self._projection(), self.config.SCREEN_SIZE, overflow=False, align_origin=True)
        self.homo_center = self.screen2globe([self.config.SCREEN_CENTER])[0]
        return True

    def _projection(self):
        """Rectify screen coordinates relative to the camera's ground intersection."""
        cx, cy = self.config.SCREEN_CENTER
        center = np.array([[1., 0., -cx], [0., 1., -cy], [0., 0., 1.]])
        rectify = np.array([[self.MAP_SCALE, 0., 0.],
                            [0., self.MAP_SCALE / np.sin(self.PITCH), 0.],
                            [0., 1. / self.HORIZON_DISTANCE, 1.]])
        return rectify @ center

    def screen2globe(self, points):
        return perspective_transform(points, self.homography.homo_data)

    def globe2screen(self, points):
        return perspective_transform(points, self.homography.homo_invt)

    def find_peaks(self, image, para):
        """
        Args:
            image (np.ndarray): Screenshot.
            para (dict): Parameters use in scipy.signal.find_peaks.

        Returns:
            np.ndarray: Image in monochrome, map borders in white, others in black.
        """
        r, g, b = cv2.split(image)
        # b = cv2.add(cv2.multiply(g, 0.6), cv2.multiply(b, 0.4))
        # image = cv2.subtract(b, r)
        cv2.convertScaleAbs(g, alpha=0.6, dst=g)
        cv2.convertScaleAbs(b, alpha=0.4, dst=b)
        cv2.add(g, b, dst=b)
        cv2.subtract(b, r, dst=b)
        image = b

        hori = self.perspective.find_peaks(image, is_horizontal=True, param=para, mask=None)
        vert = self.perspective.find_peaks(image, is_horizontal=False, param=para, mask=None)
        image = cv2.bitwise_or(hori, vert)

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        cv2.dilate(image, kernel, dst=image)

        return image

    def load(self, image):
        """
        Args:
            image (np.ndarray):
        """
        self.load_globe_map()
        start_time = time.time()

        local = self.find_peaks(self.homography.warp(image), para=self.config.OS_LOCAL_FIND_PEAKS_PARAMETERS)
        local = local.astype(np.uint8)
        local = cv2.resize(local, None, fx=self.config.OS_GLOBE_IMAGE_RESIZE, fy=self.config.OS_GLOBE_IMAGE_RESIZE)

        result = cv2.matchTemplate(self.globe, local, cv2.TM_CCOEFF_NORMED)
        _, similarity, _, loca = cv2.minMaxLoc(result)
        loca = np.array(loca) / self.config.OS_GLOBE_IMAGE_RESIZE
        # Align the rasterized map_line borders to the atlas anchors.
        loca = tuple(self.homo_center + loca - self.config.OS_GLOBE_IMAGE_PAD + (0.5, 0.75))
        self.center_loca = loca

        time_cost = round(time.time() - start_time, 3)
        logger.attr_align('globe_center', loca)
        logger.attr_align('similarity', float2str(similarity), front=float2str(time_cost) + 's')
        if similarity < 0.1:
            logger.warning('Low similarity when matching OS globe')
