from module.os.camera import OSCamera
from module.testing.screenshot import image


def assert_walk(camera, *, counter=None, badge=None):
    assert camera.device.image.shape == (720, 1280, 3)
    if counter is not None:
        assert camera.get_walk_counter() == counter
    if badge is not None:
        assert camera.walk_badge_appear() is badge


class TestWalkCounterJP:
    @image('os/fleet_walk/reference/93/counter_01_jp.png', server='jp')
    def test_reference_1(self, camera: OSCamera):
        assert_walk(camera, counter=1, badge=True)

    @image('os/fleet_walk/reference/93/counter_02_jp.png', server='jp')
    def test_reference_2(self, camera: OSCamera):
        assert_walk(camera, counter=2)

    @image('os/fleet_walk/reference/93/counter_03_jp.png', server='jp')
    def test_reference_3(self, camera: OSCamera):
        assert_walk(camera, counter=3)

    @image('os/fleet_walk/reference/93/counter_04_jp.png', server='jp')
    def test_reference_4(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/reference/93/counter_05_jp.png', server='jp')
    def test_reference_5(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/reference/93/counter_06_jp.png', server='jp')
    def test_reference_6(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/reference/93/counter_07_jp.png', server='jp')
    def test_reference_7(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/reference/93/counter_08_jp.png', server='jp')
    def test_reference_8(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/reference/93/counter_09_jp.png', server='jp')
    def test_reference_9(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/reference/93/counter_10_jp.png', server='jp')
    def test_reference_10(self, camera: OSCamera):
        assert_walk(camera, counter=0, badge=True)


class TestFleetWalkJP:
    @image('os/fleet_walk/stalled_counter_one_jp.png', server='jp')
    def test_stalled_counter(self, camera: OSCamera):
        assert_walk(camera, counter=1)

    @image('os/fleet_walk/stalled_counter_one_animated_jp.png', server='jp')
    def test_stalled_counter_during_animation(self, camera: OSCamera):
        assert_walk(camera, counter=1)

    @image('os/fleet_walk/counter_one_jp.png', server='jp')
    def test_one_step(self, camera: OSCamera):
        assert_walk(camera, counter=1)

    @image('os/fleet_walk/counter_one_animated_jp.png', server='jp')
    def test_one_step_during_animation(self, camera: OSCamera):
        assert_walk(camera, counter=1)

    @image('os/fleet_walk/counter_two_jp.png', server='jp')
    def test_two_steps(self, camera: OSCamera):
        assert_walk(camera, counter=2)

    @image('os/fleet_walk/counter_three_reference_jp.png', server='jp')
    def test_three_steps(self, camera: OSCamera):
        assert_walk(camera, counter=3)

    @image('os/fleet_walk/long_route_counter_one_jp.png', server='jp')
    def test_long_route_one_step(self, camera: OSCamera):
        assert_walk(camera, counter=1)

    @image('os/fleet_walk/long_route_counter_seven_jp.png', server='jp')
    def test_long_route_seven_steps(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/counter_absent_jp.png', server='jp')
    def test_badge_absent(self, camera: OSCamera):
        assert_walk(camera, counter=0, badge=False)

    @image('os/fleet_walk/counter_obscured_jp.png', server='jp')
    def test_counter_obscured(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/obscured/93/frame_000036_jp.png', server='jp')
    def test_partially_obscured_one(self, camera: OSCamera):
        assert_walk(camera, counter=1)

    @image('os/fleet_walk/obscured/93/frame_000069_jp.png', server='jp')
    def test_partially_obscured_two(self, camera: OSCamera):
        assert_walk(camera, counter=2)

    @image('os/fleet_walk/obscured/93/frame_000247_jp.png', server='jp')
    def test_partially_obscured_badge(self, camera: OSCamera):
        assert_walk(camera, badge=True)


class TestStalledWalkJP:
    @image('os/fleet_walk/stalled_104/frame_000000_jp.png', server='jp')
    def test_frame_0(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/stalled_104/frame_000017_jp.png', server='jp')
    def test_frame_17(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/stalled_104/frame_000025_jp.png', server='jp')
    def test_frame_25(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/stalled_104/frame_000026_jp.png', server='jp')
    def test_frame_26(self, camera: OSCamera):
        assert_walk(camera, counter=0)

    @image('os/fleet_walk/stalled_104/frame_000039_jp.png', server='jp')
    def test_frame_39(self, camera: OSCamera):
        assert_walk(camera, counter=0)
