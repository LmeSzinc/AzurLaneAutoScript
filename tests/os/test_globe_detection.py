from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from PIL import Image

from module.config.config import AzurLaneConfig
from module.map_detection.utils import perspective_transform
from module.os.assets import ZONE_PINNED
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


def test_ground_center_and_zone_round_trip(globe):
    camera = make_camera(globe, (1280, 842))
    np.testing.assert_allclose(camera.screen2globe([globe.config.SCREEN_CENTER]), [camera.globe_camera])
    for zone in camera.zones:
        camera.globe_camera = zone.location + (210, -120)
        button = camera.zone_to_button(zone)
        x1, y1, x2, y2 = button.button
        point = ((x1 + x2) / 2, (y1 + y2) / 2)
        np.testing.assert_allclose(camera.screen2globe([point])[0], zone.tap_location, atol=1)


def test_taranto_pin_and_tap_are_distinct(globe):
    camera = make_camera(globe, (2345.5, 788.75))
    port = camera.name_to_zone(5)
    np.testing.assert_allclose(port.location, Zone.point_convert((1796, 565)))
    np.testing.assert_allclose(port.tap_location, Zone.point_convert((1764, 566)))
    # The original anchor projects near the right rim at (531, 538).
    x1, y1, x2, y2 = camera.zone_to_button(port).button
    np.testing.assert_allclose(((x1+x2)/2, (y1+y2)/2), (488, 537), atol=2)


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


def test_coastal_pin_and_tap_use_their_own_sight_checks(globe):
    camera = make_camera(globe, (650, 1026.75))
    zone = camera.name_to_zone(42)
    swipes = []

    def swipe(vector):
        swipes.append(vector)
        camera.globe_camera = zone.location

    camera.globe_swipe = swipe
    sight = (50, 245, 950, 595)
    camera.globe_in_sight(zone, sight=sight, for_tap=True)
    assert not swipes
    camera.globe_in_sight(zone, sight=sight)
    assert len(swipes) == 1


@pytest.mark.parametrize('center, start, vector, pinned', [
    ((2631.5, 238.75), (586, 365), (-160, 100), False),  # St. Petersburg
    ((1437.5, -81.25), (500, 285), (0, 160), False),  # Northern edge
    ((2437.5, 946.75), (252, 247), (-89, -53), True),  # Zone 72 panel
])
def test_globe_swipe_starts_on_atlas(globe, monkeypatch, center, start, vector, pinned):
    camera = make_camera(globe, center)
    camera.is_zone_pinned = lambda: pinned
    monkeypatch.setattr('module.os.globe_camera.random_rectangle_vector_opted',
                        lambda delta, box: (start, start + delta))
    swipes = []
    camera.device.swipe = lambda a, b, name: swipes.append((a, b))
    camera.device.sleep = lambda seconds: None
    camera.globe_update = lambda: None

    camera.globe_swipe(vector)
    a, b = swipes[0]
    if pinned:
        x1, y1, x2, y2 = ZONE_PINNED.button
        assert x1 <= a[0] <= x2 and y1 <= a[1] <= y2
    origin = camera.screen2globe([a])[0]
    assert np.all((0 < origin) & (origin < GLOBE_MAP_SHAPE))
    assert np.dot(np.subtract(b, a), vector) < 0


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
