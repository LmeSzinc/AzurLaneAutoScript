from unittest.mock import Mock

import numpy as np
import pytest

from module.base.button import ButtonGrid
from module.shop_event.item import DELTA_ITEM, GRID_SHAPE, ITEM_SHAPE, PRICE_BACKGROUND_COLOR, EventShopItemGrid


@pytest.fixture
def unmatched_item():
    """Scan a card without matching templates, supplying only the OCR results."""
    grid = ButtonGrid(origin=DELTA_ITEM[:2], delta=GRID_SHAPE, button_shape=ITEM_SHAPE, grid_shape=(1, 1))
    shop_items = EventShopItemGrid(grid, templates={})
    image = np.full((*GRID_SHAPE[::-1], 3), 255, dtype=np.uint8)

    image[164:193, 28:128] = PRICE_BACKGROUND_COLOR

    def predict(price, total, count=1, has_urpt=False):
        shop_items.price_ocr.ocr = Mock(return_value=[price])
        shop_items.counter_ocr.ocr = Mock(return_value=[(count, total)])
        return shop_items.predict(image, has_urpt=has_urpt)[0]

    return predict
