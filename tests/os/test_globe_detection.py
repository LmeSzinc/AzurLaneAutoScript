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


def draw_core(camera, zone_id, dx=0, dy=0):
    # Render a reference vortex on its own plane before running real detection.
    globe = camera.globe
    detector = globe.stronghold
    location = camera.name_to_zone(zone_id).location
    point = location - camera.globe_camera + globe.homo_center
    x, y = point + (dx, dy) - 20
    corners = np.float32([[0, 0], [40, 0], [0, 40], [40, 40]])
    screen = perspective_transform(corners + (x, y), globe.vortex.homo_invt)
    transform = cv2.getPerspectiveTransform(corners, screen.astype(np.float32))
    camera.device.image[:, :, 0] = cv2.warpPerspective(detector.template, transform, (1280, 720))


@pytest.mark.parametrize('zone_id, center, delta, expected', [
    # Rectified camera centers and expected ground taps.
    (23, (791, 994), (-1, 0), (631, 405)),
    (21, (781, 924), (1, 0), (532, 386)),
    (11, (289, 1204), (0, 0), (382, 478)),
])
def test_vortex_drops_to_ground(globe, zone_id, center, delta, expected):
    camera = make_camera(globe, center)
    draw_core(camera, zone_id, *delta)
    button = camera._globe_predict_stronghold(zone_id)
    assert button.name == f'ZONE_{zone_id}'
    x1, y1, x2, y2 = button.button
    np.testing.assert_allclose(((x1+x2)/2, (y1+y2)/2), expected, atol=2)


@pytest.mark.parametrize('zone_id, center', [
    pytest.param(42, (619.5, 822.75), id='en-42'),
    pytest.param(125, (1953.5, 618.75), id='jp-125'),
    pytest.param(72, (2331.5, 984.75), id='tw-72'),
])
def test_coastal_vortex_uses_interior_tap(globe, zone_id, center):
    camera = make_camera(globe, center)
    zone = camera.name_to_zone(zone_id)
    draw_core(camera, zone_id)
    button = camera._globe_predict_stronghold(zone)
    assert button.button == camera.zone_to_button(zone).button


def test_no_tap_on_red_background_or_outside_sight(globe):
    camera = make_camera(globe, (791, 994))
    camera.device.image[:] = (210, 40, 70)
    assert camera._globe_predict_stronghold(23) is None
    camera.globe_camera = (410, 892)
    draw_core(camera, 23)
    assert camera._globe_predict_stronghold(23) is None


@pytest.mark.parametrize('divisor, green, expected', [
    (24, 0, None),       # Even a red core needs some contrast.
    (12, 0, (0, 0)),     # A red core can be surrounded by a bright glow.
    (8, 130, None),      # A weakly colored core needs higher contrast.
    (4, 130, (0, 0)),
])
def test_core_contrast(globe, divisor, green, expected):
    detector = globe.stronghold
    patch = np.zeros((*detector.core.shape, 3), dtype=np.uint8)
    patch[:, :, 0] = 130 + np.pad(detector.template, detector.SEARCH) // divisor
    patch[:, :, 1] = green
    assert detector.match(patch) == expected


def test_boundary_peak_requires_red_core_and_keeps_zone_anchor(globe):
    camera = make_camera(globe, (791, 994))
    draw_core(camera, 23, dx=globe.stronghold.SEARCH)
    button = camera._globe_predict_stronghold(23)
    anchor = camera.zone_to_button(camera.name_to_zone(23))
    np.testing.assert_allclose(button.button, anchor.button, atol=1)

    camera.device.image[:, :, 1] = camera.device.image[:, :, 0] // 2
    assert camera._globe_predict_stronghold(23) is None


def test_vortex_warp_with_fractional_origin(globe, monkeypatch):
    # Older NumPy scalars can return floats from round().
    monkeypatch.setattr('module.map_detection.homography.round', np.round, raising=False)
    image = np.broadcast_to(np.arange(1280, dtype=np.float32), (720, 1280)).copy()
    patch = globe.vortex.warp(image, area=(386.5, 663.0, 451.5, 728.0))
    assert patch.shape == (65, 65)
    expected = perspective_transform(np.array([[386.5, 663.0]]), globe.vortex.homo_invt)
    assert patch[0, 0] == pytest.approx(expected[0, 0], abs=0.02)


@pytest.mark.parametrize('plane', ['homography', 'vortex'])
def test_plane_round_trip_and_local_warp(globe, plane):
    projection = getattr(globe, plane)
    pixels = np.array([[230., 270.], [640., 360.], [940., 570.]])
    points = perspective_transform(pixels, projection.homo_data)
    np.testing.assert_allclose(perspective_transform(points, projection.homo_invt), pixels, atol=1e-6, rtol=0)

    image = np.random.default_rng(23).integers(256, size=(720, 1280, 3), dtype=np.uint8)
    x, y = np.rint(globe.homo_center).astype(int)
    full = projection.warp(image)
    patch = projection.warp(image, area=(x-32, y-32, x+33, y+33))
    # OpenCV can round 8-bit interpolation differently for local and full warps.
    np.testing.assert_allclose(patch, full[y-32:y+33, x-32:x+33], atol=1, rtol=0)


@pytest.mark.parametrize('zone_id, center, core', [
    (23, (791, 994), (630.43, 394.05)),
    # The same vortex near opposite edges, where height changes horizontal parallax.
    (23, (1159.5, 854.75), (212.87, 535.79)),
    (23, (503.5, 854.75), (955.65, 535.87)),
    (21, (781, 924), (528.68, 374.76)),
    (11, (289, 1204), (372.88, 468.36)),
])
def test_vortex_aligns_with_zone(globe, zone_id, center, core):
    camera = make_camera(globe, center)
    location = camera.name_to_zone(zone_id).location
    point = perspective_transform([core], globe.vortex.homo_data)[0]
    np.testing.assert_allclose(point - globe.homo_center + center, location, atol=2)
    np.testing.assert_allclose(globe.globe2screen([point]), camera.globe2screen([location]), atol=2)
