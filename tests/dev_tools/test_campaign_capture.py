from unittest import TestCase

import numpy as np


class TestMapSwipeDistance(TestCase):
    def test_pixel_priority_and_legacy_fallback(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from module.map.camera import Camera
        from module.config.config import AzurLaneConfig

        cfg = AzurLaneConfig('template')
        self.assertIsNone(cfg.MAP_SWIPE_DISTANCE)
        camera = SimpleNamespace(config=cfg, device=Mock(), update=Mock())
        cfg.MAP_SWIPE_OPTIMIZE = False
        cfg.merge(SimpleNamespace(MAP_SWIPE_DISTANCE=(152.35, 107.727)))
        for method in ('ADB', 'minitouch', 'MaaTouch'):
            cfg.Emulator_ControlMethod = method
            self.assertTrue(Camera._map_swipe(camera, (2, -1.5)))
            np.testing.assert_allclose(camera.device.swipe_vector.call_args.args[0], [-304.7, 161.5905])
        self.assertFalse(Camera._map_swipe(camera, (0.1, 0)))
        self.assertEqual(camera.update.call_count, 3)
        camera.view = SimpleNamespace(swipe_base=np.array([126., 87.]))
        cfg.MAP_SWIPE_DISTANCE = None
        for method, multiplier in [('ADB', cfg.MAP_SWIPE_MULTIPLY),
                                   ('minitouch', cfg.MAP_SWIPE_MULTIPLY_MINITOUCH),
                                   ('MaaTouch', cfg.MAP_SWIPE_MULTIPLY_MAATOUCH)]:
            cfg.Emulator_ControlMethod = method
            self.assertTrue(Camera._map_swipe(camera, (2, -1.5)))
            np.testing.assert_allclose(camera.device.swipe_vector.call_args.args[0],
                                       camera.view.swipe_base * multiplier * [-2, 1.5])
