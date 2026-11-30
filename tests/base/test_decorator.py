from types import SimpleNamespace

from module.base.base import ModuleBase
from module.base.decorator import cached_on_screenshot


class Page(ModuleBase):
    @cached_on_screenshot
    def loaded_image(self):
        return next(self.loop(skip_first=False))


def test_screenshot_cache_follows_the_last_frame_read_by_the_getter():
    page = object.__new__(Page)
    page.device = SimpleNamespace()

    def screenshot():
        page.device.image = object()
        return page.device.image

    page.device.screenshot = screenshot
    first = page.loaded_image
    frames = page.loop()
    assert next(frames) is first
    assert page.loaded_image is first

    next(frames)
    second = page.loaded_image
    assert second is page.device.image
    assert second is not first
    assert page.loaded_image is second
