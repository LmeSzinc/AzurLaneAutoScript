from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from PIL import Image

from module.config.config import AzurLaneConfig
from module.map_detection.utils import perspective_transform
from module.os.globe_camera import GlobeCamera
from module.os.globe_detection import GLOBE_MAP, GLOBE_MAP_SHAPE, GlobeDetection
from module.os.globe_zone import Zone


@pytest.fixture(scope='module')
def globe():
    detection = GlobeDetection(AzurLaneConfig('template'))
    detection.load_globe_map()
    return detection


def make_camera(globe, center):
    camera = object.__new__(GlobeCamera)
    camera.config = globe.config
    camera.globe = globe
    camera.globe_camera = center
    camera.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
    return camera


def test_globe_bounds_match_lua_atlas():
    with Image.open(GLOBE_MAP) as atlas:
        assert atlas.mode == 'L'
        assert atlas.size == GLOBE_MAP_SHAPE == (2560, 1684)
    np.testing.assert_allclose(Zone.point_convert((0, 0)), (0, 1684))
    np.testing.assert_allclose(Zone.point_convert((2048, 1347)), (2560, 0.25))


def test_globe_match_above_north_edge():
    # Panning north can put the screen center outside the atlas.
    globe = GlobeDetection(AzurLaneConfig('template'))
    globe.load_globe_map()
    center = np.array([1437, -82])
    x, y = globe.homo_center - center
    with Image.open(GLOBE_MAP) as image:
        atlas = cv2.GaussianBlur(np.asarray(image), (5, 5), 1)
    transform = globe.homography.homo_invt @ np.array([[1., 0., x], [0., 1., y], [0., 0., 1.]])
    borders = cv2.warpPerspective(atlas, transform, (1280, 720))
    image = cv2.merge((np.zeros_like(borders), borders, borders))
    globe.load(image)
    np.testing.assert_allclose(globe.center_loca, center, atol=2)


def test_plane_round_trip_and_local_warp(globe):
    projection = globe.homography
    pixels = np.array([[230., 270.], [640., 360.], [940., 570.]])
    points = perspective_transform(pixels, projection.homo_data)
    np.testing.assert_allclose(perspective_transform(points, projection.homo_invt), pixels, atol=1e-6, rtol=0)

    image = np.random.default_rng(23).integers(256, size=(720, 1280, 3), dtype=np.uint8)
    x, y = np.rint(globe.homo_center).astype(int)
    full = projection.warp(image)
    patch = projection.warp(image, area=(x-32, y-32, x+33, y+33))
    # OpenCV can round 8-bit interpolation differently for local and full warps.
    np.testing.assert_allclose(patch, full[y-32:y+33, x-32:x+33], atol=1, rtol=0)
