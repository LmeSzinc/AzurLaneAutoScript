"""Screenshot golden results; awaiting human review of collection/ images."""
import cv2
import numpy as np

from module.testing.screenshot import image

from module.island.business import BUSINESS_ENTRANCE_AREA, IslandBusiness


class TestOverviewJP:
    @image('island/business/ac63e8ab', server='jp')
    def test_running_eatery_on_shifted_grid(self, main: IslandBusiness):
        # Human review confirmed this capture uses the shifted business grid.
        main.shifted = True
        button = main.current_restaurant_button()
        restaurant_id = main.get_restaurant_id(button)
        actual = dict(shifted=main.shifted, area=button.area, restaurant_id=restaurant_id,
                      running=main.is_restaurant_running(button.crop(BUSINESS_ENTRANCE_AREA)),
                      resting=main.is_restaurant_resting(button.crop(BUSINESS_ENTRANCE_AREA)),
                      remaining_seconds=main.get_remain_time(restaurant_id).total_seconds())
        regions = [(button.area, 'restaurant #0 id={} running={} resting={}'.format(
            actual['restaurant_id'], actual['running'], actual['resting']))]
        main.device.review(actual, regions)
        assert actual == {
            'shifted': True,
            'area': (210, 168, 1203, 329),
            'restaurant_id': 603,
            'running': True,
            'resting': False,
            'remaining_seconds': 12462.0,
        }

    @image('island/business/ac63e8ab', server='jp')
    def test_shifted_list_keeps_identity_and_entrance_together(self, main: IslandBusiness):
        original = main.device.image

        def shifted(dy):
            return cv2.warpAffine(original, np.float32([[1, 0, 0], [0, 1, dy]]), (1280, 720))

        main.device.image = shifted(20)
        button = main.get_restaurant_button(603)
        assert main.get_restaurant_id(button) == 603
        assert button.area[1] == 188
        assert main.is_restaurant_running(button.crop(BUSINESS_ENTRANCE_AREA))
        # The timer becomes readable after the card moves up 30 pixels.
        x1, y1, x2, y2 = button.crop((851, 11, 913, 38)).area
        main.device.image[y1:y2, x1:x2] = 0

        def screenshot():
            main.device.image = shifted(-10)
            return main.device.image

        main.device.screenshot = screenshot
        assert main.get_remain_time(603).total_seconds() == 12462.0
        assert main.get_restaurant_button(603).area[1] == 158


class TestOverviewCN:
    @image('island/business/1f0411b9', server='cn')
    def test_running_bear_restaurant(self, main: IslandBusiness):
        main.shifted = True
        button = main.current_restaurant_button()
        restaurant_id = main.get_restaurant_id(button)
        actual = dict(shifted=main.shifted, area=button.area, restaurant_id=restaurant_id,
                      running=main.is_restaurant_running(button.crop(BUSINESS_ENTRANCE_AREA)),
                      resting=main.is_restaurant_resting(button.crop(BUSINESS_ENTRANCE_AREA)),
                      remaining_seconds=main.get_remain_time(restaurant_id).total_seconds())
        regions = [(button.area, 'restaurant #0 id={} running={} resting={}'.format(
            actual['restaurant_id'], actual['running'], actual['resting']))]
        main.device.review(actual, regions)
        assert actual == {
            'shifted': True,
            'area': (210, 167, 1203, 328),
            'remaining_seconds': 5588.0,
            'restaurant_id': 602,
            'resting': False,
            'running': True,
        }
