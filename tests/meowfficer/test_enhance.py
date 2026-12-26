from unittest.mock import Mock

import numpy as np

from module.meowfficer import enhance


def make_main(monkeypatch):
    main = object.__new__(enhance.MeowfficerEnhance)
    main.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
    main.config = Mock(MeowfficerTrain_EnhanceIndex=7)
    main.meow_additional = Mock(return_value=False)
    monkeypatch.setattr(enhance, 'Timer', Mock())
    main.device.screenshot.side_effect = [None] * 5
    return main


def test_switch_to_seventh_meowfficer(monkeypatch):
    main = make_main(monkeypatch)
    # Unselected bottom-row labels can include one white scanline.
    main.device.image[384, 1011:1081] = 255

    def select(button):
        assert button.area == enhance.MEOWFFICER_FEED_GRID[2, 1].area
        # The selected ring in #6031 has only 98 matching pixels.
        main.device.image[385, 1011:1039] = 255

    main.device.click.side_effect = select
    assert main._meow_select()
    main.device.click.assert_called_once()


def test_unconfirmed_target_never_enters_enhancement(monkeypatch):
    main = make_main(monkeypatch)
    monkeypatch.setattr(enhance.MEOWFFICER_COINS, 'ocr', lambda image: 2000)
    main.meow_enhance_enter = Mock()

    assert main._meow_enhance() == 'selection_failed'
    assert main.device.click.call_count == 3
    main.meow_enhance_enter.assert_not_called()
