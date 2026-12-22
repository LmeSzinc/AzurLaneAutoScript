import time

import cv2
import numpy as np

from module.base.decorator import cached_property
from module.base.utils import area_offset, float2str, load_image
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
    # world/mark/guangzhu groups 1 and 2 sit at local Y = 0.2.
    # Lua's PIXEL_PER_UNIT is 100. Express height in rectified atlas pixels.
    VORTEX_HEIGHT = 0.2 * 100 * GLOBE_MAP_SCALE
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

    @cached_property
    def vortex(self) -> Homography:
        """Rectify the elevated core onto the same canvas as the ground."""
        # Parallel planes share a vanishing line. Scale around the center ray
        # and account for its intersection with the higher plane being nearer.
        x, y = self.homo_center
        camera_height = self.MAP_SCALE * self.HORIZON_DISTANCE * np.cos(self.PITCH)
        ratio = 1 - self.VORTEX_HEIGHT / camera_height
        shift = self.VORTEX_HEIGHT / np.tan(self.PITCH)
        transform = np.array([[ratio, 0., (1 - ratio) * x],
                              [0., ratio, (1 - ratio) * y + shift],
                              [0., 0., 1.]])
        vortex = Homography(self.config)
        vortex.set_canvas(transform @ self.homography.homo_data, self.homography.homo_size)
        return vortex

    @cached_property
    def stronghold(self) -> 'StrongholdDetector':
        return StrongholdDetector()

    def screen2globe(self, points):
        return perspective_transform(points, self.homography.homo_data)

    def globe2screen(self, points):
        return perspective_transform(points, self.homography.homo_invt)

    def predict_stronghold(self, image, location, camera):
        """Find the vortex above a zone and return its ground-plane tap."""
        point = location - camera + self.homo_center
        patch = self.vortex.warp(image, area_offset(self.stronghold.area, point))
        offset = self.stronghold.match(patch)
        if offset is None:
            return None
        # Drop the core vertically by projecting the same horizontal point
        # on the map plane. Never intersect the original screen ray twice.
        u, v = self.globe2screen([point + offset])[0]
        return round(u), round(v)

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


class StrongholdDetector:
    """Match the vortex core in a rectified globe patch."""

    SEARCH = 12

    def __init__(self):
        self.template = load_image('./assets/map_detection/os_stronghold.png')
        half = self.template.shape[0] // 2 + self.SEARCH
        self.area = (-half, -half, half + 1, half + 1)
        y, x = np.ogrid[-half:half+1, -half:half+1]
        radius2 = x*x + y*y
        self.core = (radius2 < 10**2).astype(np.uint8)
        self.ring = ((radius2 > 20**2) & (radius2 < 30**2)).astype(np.uint8)

    def match(self, patch):
        """Return the core offset in a rectified RGB patch, or None."""
        # A red core can remain visible even when the surrounding glow is bright.
        r, g, _, _ = cv2.mean(patch, self.core)
        contrast = r - cv2.mean(patch, self.ring)[0]
        strong_red = r - g >= 110
        if contrast < (10 if strong_red else 35):
            return None
        feature = cv2.subtract(cv2.extractChannel(patch, 0), cv2.extractChannel(patch, 1))
        scores = cv2.matchTemplate(feature, self.template, cv2.TM_CCOEFF_NORMED)
        _, score, _, peak = cv2.minMaxLoc(scores)
        dx, dy = peak[0] - self.SEARCH, peak[1] - self.SEARCH
        if score < 0.20:
            return None
        if max(abs(dx), abs(dy)) == self.SEARCH:
            # A clipped peak cannot refine the ground tap. Keep the zone anchor.
            return (0, 0) if strong_red else None
        return dx, dy
