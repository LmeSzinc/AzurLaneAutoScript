import cv2
import numpy as np

from module.base.button import Button
from module.base.decorator import cached_property
from module.exception import MapDetectionError
from module.logger import logger
from module.map.camera import Camera
from module.map.map_base import location2node, location_ensure
from module.map_detection.os_grid import OSGrid
from module.map_detection.utils_assets import ASSETS
from module.map_detection.view import View
from module.os.assets import TEMPLATE_WALK_COUNTER_1, TEMPLATE_WALK_COUNTER_2, TEMPLATE_WALK_COUNTER_3
from module.os.map_operation import OSMapOperation
from module.os.radar import Radar


# Centered numeral area at 1280x720, with four pixels of positional tolerance.
WALK_COUNTER_SEARCH_AREA = (570, 249, 598, 274)
WALK_COUNTER_SIMILARITY = 0.95


class OSCamera(OSMapOperation, Camera):
    radar: Radar
    fleet_current: tuple

    @cached_property
    def _walk_badge_arc(self):
        # Counter centre (584, 261). Only the upper left arc survives both
        # two-digit numbers and overlap with the next fleet on the right.
        y, x = np.mgrid[-14:9, -16:-6]
        coverage = np.clip(1.7 - np.abs(np.hypot(x, y) - 11.2), 0, 1)
        return (coverage * 255).astype(np.uint8)

    @staticmethod
    def _os_walk_button(grid):
        """Confine the entire randomized tap to the visible part of the grid."""
        if not isinstance(grid, OSGrid):
            return grid
        x1, y1, x2, y2 = grid.button
        mask = ASSETS.ui_mask_os_in_map
        if not (0 <= x1 <= x2 < mask.shape[1] and 0 <= y1 <= y2 < mask.shape[0]):
            return None
        # random_rectangle_point includes both endpoints.
        visible = mask[y1:y2 + 1, x1:x2 + 1]
        if visible.all():
            return grid

        # Chessboard distance gives an inscribed square even for a curved radar edge.
        padded = np.pad(visible, 1, mode='constant', constant_values=0)
        distance = cv2.distanceTransform(padded, cv2.DIST_C, 3)
        _, size, _, (x, y) = cv2.minMaxLoc(distance)
        radius = int(size) - 1 - 6  # Leave six pixels between the tap and the boundary.
        if radius < 2:
            return None
        x, y = x1 + x - 1, y1 + y - 1
        area = (x - radius, y - radius, x + radius, y + radius)
        return Button(area=area, color=(), button=area, name=str(grid))

    def _map_swipe(self, vector, box=(239, 128, 993, 628)):
        return super()._map_swipe(vector, box=box)

    def _update_view(self):
        if not super()._update_view():
            return False

        # Only global camera positioning uses map edges as absolute coordinates.
        # With the fixed OpSi homography below, the bottom of TB's message
        # at screen y=244 maps to y=451. Allow five screen pixels of tolerance.
        backend = self.view.backend
        for edge in (backend.lower_edge, backend.upper_edge):
            if edge is not None and abs(edge - 451) <= 10:
                return not self.handle_tb_message()
        return True

    def _view_init(self):
        if not hasattr(self, 'view'):
            storage = ((10, 7), [(110.307, 103.657), (1012.311, 103.657), (-32.959, 600.567), (1113.057, 600.567)])
            view = View(self.config, mode='os', grid_class=OSGrid)
            view.detector_set_backend('homography')
            view.backend.load_homography(storage=storage)
            self.view = view

    @cached_property
    def radar(self):
        """
        Returns:
            Radar:
        """
        return Radar(self.config)

    def predict_radar(self):
        """
        Scan radar and merge it into map
        """
        self.radar.predict(self.device.image)
        self.radar.show()

    def walk_grid_offset(self):
        """Return the grid offset without substituting a centered view on detection failure."""
        self._view_init()
        try:
            self.view.load(self.device.image)
        except MapDetectionError:
            return None
        return self.view.backend.homo_loca

    def walk_badge_appear(self):
        """Detect the turn badge without reading its value in the fleet-following view."""
        image = self.image_crop((564, 243, 582, 274), copy=False)
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        arc = self._walk_badge_arc
        scores = cv2.matchTemplate(gray, arc, cv2.TM_CCOEFF_NORMED)
        _, score, _, (x, y) = cv2.minMaxLoc(scores)
        if score < 0.65:
            return False
        # Normalized correlation alone also matches faint patterns on the sea.
        h, w = arc.shape
        patch = gray[y:y + h, x:x + w]
        return bool(patch[arc > 216].mean() > 170)

    def get_walk_counter(self):
        """
        Returns:
            int: 1, 2 or 3 if matched, otherwise 0 (including an absent badge).
        """
        image = self.image_crop(WALK_COUNTER_SEARCH_AREA, copy=False)
        templates = (TEMPLATE_WALK_COUNTER_1, TEMPLATE_WALK_COUNTER_2, TEMPLATE_WALK_COUNTER_3)
        for counter, template in enumerate(templates, start=1):
            if template.match(image, similarity=WALK_COUNTER_SIMILARITY):
                return counter
        return 0

    def grid_is_in_sight(self, grid, camera=None, sight=None):
        location = location_ensure(grid)
        camera = location_ensure(camera) if camera is not None else self.camera
        if sight is None:
            sight = self.map.camera_sight

        diff = np.array(location) - camera
        if diff[1] > sight[3]:
            y = diff[1] - sight[3]
        elif diff[1] < sight[1]:
            y = diff[1] - sight[1]
        else:
            y = 0
        if diff[0] > sight[2]:
            x = diff[0] - sight[2]
        elif diff[0] < sight[0]:
            x = diff[0] - sight[0]
        else:
            x = 0
        return x == 0 and y == 0

    # def ensure_edge_insight(self, reverse=False, preset=None, swipe_limit=(4, 3)):
    #     return super().ensure_edge_insight(reverse=reverse, preset=preset, swipe_limit=swipe_limit)
    #
    # def focus_to(self, location, swipe_limit=(4, 3)):
    #     return super().focus_to(location, swipe_limit=swipe_limit)

    def _get_map_outside_button(self):
        """
        Returns:
            Button: Click outside of map.
        """
        for _ in range(2):
            if self.view.left_edge:
                edge = self.view.backend.left_edge
                area = (113, 185, edge.get_x(290), 290)
            elif self.view.right_edge:
                edge = self.view.backend.right_edge
                area = (edge.get_x(360), 360, 1280, 560)
            else:
                logger.info('No left edge or right edge')
                self.ensure_edge_insight()
                continue

            button = Button(area=area, color=(), button=area, name='MAP_OUTSIDE')
            return button

    def update_os(self):
        """Detect the local OpSi map once on the current frame."""
        self._view_init()

        try:
            self.view.load(self.device.image)
        except (MapDetectionError, AttributeError) as e:
            logger.warning(e)
            logger.warning('Assuming camera is focused on grid center')

            def empty(*args, **kwargs):
                pass

            # Build a centered view on the same image without running detection again.
            backup, self.view.backend.load = self.view.backend.load, empty
            self.view.backend.homo_loca = (53, 60)
            self.view.backend.left_edge = False
            self.view.backend.right_edge = False
            self.view.backend.lower_edge = False
            self.view.backend.upper_edge = False
            try:
                self.view.load(self.device.image)
            finally:
                self.view.backend.load = backup

    def convert_radar_to_local(self, location):
        """
        Converts the coordinate on radar to the coordinate of local map view,
        also handles a rare game bug.

        Usually, OPSI camera focus on current fleet, which is (5, 4) in local view.
        The convert should be `local = view[np.add(radar, view.center_loca)]`
        However, Azur Lane may bugged, not focusing current.
        In this case, the convert should base on fleet position.

        Args:
            location: (x, y), Position on radar.

        Returns:
            OSGrid: Grid instance in self.view
        """
        location = location_ensure(location)

        fleets = self.view.select(is_current_fleet=True)
        if fleets.count == 1:
            center = fleets[0].location
        elif fleets.count > 1:
            logger.warning(f'Convert radar to local, but found multiple current fleets: {fleets}')
            fleets = fleets.sort_by_camera_distance(self.view.center_loca)
            center = fleets[0].location
            logger.warning(
                f'Assuming the nearest fleet to camera canter is current fleet: {location2node(center)}')
        else:
            logger.warning(f'Convert radar to local, but current fleet not found. '
                           f'Assuming camera center is current fleet: {location2node(self.view.center_loca)}')
            center = self.view.center_loca

        try:
            local = self.view[np.add(location, center)]
        except KeyError:
            logger.warning(f'Convert radar to local, but target grid not in local view. '
                           f'Assuming camera center is current fleet: {location2node(self.view.center_loca)}')
            center = self.view.center_loca
            local = self.view[np.add(location, center)]

        logger.info('Radar %s -> Local %s (fleet=%s)' % (
            str(location),
            location2node(local.location),
            location2node(center)
        ))
        return local
