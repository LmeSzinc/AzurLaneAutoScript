import cv2
import numpy as np

import module.config.server as server

from module.base.utils import color_similarity_2d, rgb2luma
from module.logger import logger
from module.ocr.ocr import Ocr, Digit
from module.shop_event.assets import TEMPLATE_COUNTER_PREFIX
from module.shop_event.selector import FILTER_REGEX
from module.statistics.item import Item, ItemGrid

ITEM_SHAPE = (63, 63)
GRID_SHAPE = (152, 206)
DELTA_PRICE_BACKGROUND = (14, 164)
DELTA_ITEM = (45, 44, 45 + ITEM_SHAPE[0], 33 + ITEM_SHAPE[1])
DELTA_AMOUNT = (13, 144, 136, 160)
DELTA_PRICE = (28, 164, 128, 193)
DELTA_TAG = (108, 30, 155, 52)
COUNTER_COLOR = (106, 120, 131)
COUNTER_BACKGROUND_SIMILARITY = 150
PRICE_BACKGROUND_COLOR = (61, 78, 91)
PRICE_BACKGROUND_SIMILARITY = 230
PRICE_BAR_MARGIN_Y = 4
PRICE_ICON_WIDTH = 20
ICON_MATCH_SIMILARITY = 0.8


class CounterOcr(Ocr):
    def __init__(self, buttons, lang='azur_lane', letter=(255, 255, 255), threshold=128,
                 alphabet='0123456789/IDSB', name=None):
        super().__init__(buttons, lang=lang, letter=letter, threshold=threshold, alphabet=alphabet, name=name)

    def pre_process(self, image):
        mask = color_similarity_2d(image, (255, 255, 255))
        similarity = np.min(mask, axis=0)
        match = np.where(similarity < COUNTER_BACKGROUND_SIMILARITY)[0]
        if len(match):
            # The label is centered with the numbers, so its start moves with the stock.
            prefix_width = TEMPLATE_COUNTER_PREFIX.image.shape[1]
            digits_left = match[0] + prefix_width
            if digits_left < image.shape[1]:
                image = image[:, digits_left:]
        image = super().pre_process(image)
        return image

    def after_process(self, result):
        result = super().after_process(result)
        result = result.replace('I', '1').replace('D', '0').replace('S', '5')
        result = result.replace('B', '8')
        return result

    @staticmethod
    def parse_result(result):
        parts = result.split('/') if result else []
        if len(parts) != 2 or not all(part.isdigit() for part in parts):
            logger.warning(f'Invalid counter format: {result}')
            return [0, 0]

        current, total = [int(part) for part in parts]
        if total <= 0 or current > total or result != f'{current}/{total}':
            logger.warning(f'Invalid counter value: {result}')
            return [0, 0]
        return [current, total]

    def ocr(self, image, direct_ocr=False):
        """
        Do OCR on a counter, such as `14/15`, and returns 14, 15

        Args:
            image:
            direct_ocr:

        Returns:
            list[list[int]: [[current, total]].
        """
        result_list = super().ocr(image, direct_ocr=direct_ocr)
        if isinstance(result_list, list):
            return [self.parse_result(result) for result in result_list]
        return self.parse_result(result_list)


def price_background_mask(image):
    # Ignore the top and bottom borders after scrolling. Keep the full height for digit OCR.
    return color_similarity_2d(image[PRICE_BAR_MARGIN_Y:-PRICE_BAR_MARGIN_Y], PRICE_BACKGROUND_COLOR)


class PriceOcr(Digit):
    def pre_process(self, image):
        mask = price_background_mask(image)
        similarity = np.min(mask, axis=0)
        match = np.where(similarity < PRICE_BACKGROUND_SIMILARITY)[0]
        if len(match):
            digits_left = match[0] + PRICE_ICON_WIDTH
            if digits_left < image.shape[1]:
                image = image[:, digits_left:]
        image = super().pre_process(image)
        return image


URPT_PRICE_IN_PT = 150  # 1 URpt costs 150 pt
COIN_PRICE_IN_URPT = 1  # Price per coin bundle
UR_SHIP_PRICES_IN_URPT = [200, 300]  # UR Ships cost 200 or 300 URpt

# Only fall back to (price, original limit) for offers with changing icons.
PT_ITEM_NAMES = {
    (1000, 1): 'EventItem',
    (1000, 2): 'EventItem',
    (2000, 1): 'EventItem',
    (2000, 2): 'EventItem',
    (3000, 1): 'EventItem',
    (10000, 1): 'EventItem',
    (8000, 1): 'ShipSSR',
    (8000, 5): 'ShipSSR',
    (135, 15): 'GearDesignPlan',
    (2000, 4): 'Meta',
    (2000, 10): 'SkinBox',
    (500, 30): 'PR',
    (1000, 10): 'DR',
}


class EventShopItem(Item):
    IMAGE_SHAPE = ITEM_SHAPE

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.next_item = None
        self.buy_amount = None
        self.total_count = -1
        self.count = 1

    def __str__(self):
        name = f'{self.name}_{self.count}/{self.total_count}_{self.cost}_x{self.price}'

        if self.tag is not None:
            name = f'{name}_{self.tag}'

        return name

    def predict_valid(self):
        luma = rgb2luma(self.image)
        return np.mean(luma > 127) >= 0.2

    def release_scan(self):
        self.image_raw = None
        self._button = None

    @property
    def is_ship(self):
        return self.name in ('ShipUR', 'ShipSSR')

    @property
    def is_unobtained_ssr(self):
        # The label can linger after the first copy is purchased.
        return self.name == 'ShipSSR' and self.tag == 'unobtained' and self.count == self.total_count

    @property
    def is_locked_meta(self):
        return self.name == 'Meta' and self.count > 0 and not self.is_valid

    def same_icon(self, other):
        # Match the center so the icon can shift in either direction after scrolling.
        margin = 6
        template = self.image[margin:-margin, margin:-margin]
        score = cv2.matchTemplate(other.image, template, cv2.TM_CCOEFF_NORMED)
        return score.max() > ICON_MATCH_SIMILARITY

    def matches(self, actual):
        if actual.is_locked_meta or self.is_unobtained_ssr != actual.is_unobtained_ssr:
            return False
        if (self.name, self.cost, self.price) != (actual.name, actual.cost, actual.price):
            return False
        if (self.count, self.total_count) != (actual.count, actual.total_count):
            return False
        # A crystal scanned before buying its ship still has the lock overlay.
        return self.is_locked_meta or self.same_icon(actual)

    def __eq__(self, other):
        # Keep identical offers in separate slots for Filter.apply().
        return self is other

    def _predict_event_item(self, has_urpt):
        key = self.price, self.total_count
        if has_urpt:
            # A single-currency JP shop also sells furniture for 300 pt.
            if self.price in UR_SHIP_PRICES_IN_URPT and self.total_count == 1:
                return 'ShipUR'
            if key == (URPT_PRICE_IN_PT, 500):
                return 'URpt'
            if key == (COIN_PRICE_IN_URPT, 350):
                return 'Coin'
        return PT_ITEM_NAMES.get(key, self.name)

    def correct_name_and_cost(self, has_urpt=False):
        if not self.is_known_item() or self.name == 'Unknown':
            self.name = self._predict_event_item(has_urpt)
        key = self.price, self.total_count
        if self.name == 'ShipUR' or (self.name == 'Coin' and key == (COIN_PRICE_IN_URPT, 350)):
            self.cost = 'URpt'
        else:
            self.cost = 'pt'

    def predict_genre(self):
        self.group, self.sub_genre, self.tier = None, None, None

        result = FILTER_REGEX.match(self.name.lower())
        if result:
            self.group, self.sub_genre, self.tier = result.groups()


class EventShopItemGrid(ItemGrid):
    item_class = EventShopItem
    # Fractional scroll offsets can lower a matching icon's score to 0.90.
    similarity = 0.90

    def __init__(self,
                 grids,
                 templates,
                 template_area=(2, 2, ITEM_SHAPE[0] - 2, ITEM_SHAPE[1] - 2),
                 amount_area=(31, 50, ITEM_SHAPE[0], ITEM_SHAPE[1]),
                 cost_area=(DELTA_PRICE[0] - DELTA_ITEM[0], DELTA_PRICE[1] - DELTA_ITEM[1],
                            DELTA_PRICE[2] - DELTA_ITEM[0], DELTA_PRICE[3] - DELTA_ITEM[1]),
                 price_area=(DELTA_PRICE[0] - DELTA_ITEM[0], DELTA_PRICE[1] - DELTA_ITEM[1],
                             DELTA_PRICE[2] - DELTA_ITEM[0], DELTA_PRICE[3] - DELTA_ITEM[1]),
                 tag_area=(DELTA_TAG[0] - DELTA_ITEM[0], DELTA_TAG[1] - DELTA_ITEM[1],
                           DELTA_TAG[2] - DELTA_ITEM[0], DELTA_TAG[3] - DELTA_ITEM[1]),
                 counter_area=(DELTA_AMOUNT[0] - DELTA_ITEM[0], DELTA_AMOUNT[1] - DELTA_ITEM[1],
                               DELTA_AMOUNT[2] - DELTA_ITEM[0], DELTA_AMOUNT[3] - DELTA_ITEM[1]),
                 ):
        super().__init__(grids, templates, template_area, amount_area, cost_area, price_area, tag_area)
        counter_lang = 'cnocr' if server.server in ('en', 'tw') else 'azur_lane'
        # EN often loses the slash in 4/4 at the default threshold.
        threshold = 216 if server.server == 'en' else 128
        self.counter_ocr = CounterOcr([], lang=counter_lang, letter=COUNTER_COLOR,
                                      threshold=threshold, name="CounterOcr")
        self.counter_area = counter_area
        self.price_ocr = PriceOcr([], letter=(221, 221, 221), name='Price_ocr')

    def load_template_folder(self, folder):
        loaded = set(self.templates)
        super().load_template_folder(folder)
        for name in self.templates.keys() - loaded:
            if name.startswith('Plate'):
                # T3 plates share the same purple border. Match the symbol in the center.
                self.templates[name] = self.templates[name][14:-14, 14:-14]
            elif name.split('_')[0] in ('PR', 'DR'):
                # Match the colored upper-right corner above the lettering and quantity.
                self.templates[name] = self.templates[name][1:31, -31:-1]

    @staticmethod
    def predict_tag(image):
        # White text makes the label's average color unreliable.
        red = color_similarity_2d(image, (255, 72, 72)) >= 205
        if np.mean(red) > 0.5:
            return 'unobtained'
        return None

    def predict(self, image, has_urpt=False, button=None):
        # The price bar stays visible on sold-out and locked cards, but not on empty slots.
        self.items = []
        price_images = []
        cells = [button] if button else self.grids.buttons
        for cell in cells:
            item = self.item_class(image, cell)
            price_image = item.crop(self.price_area)
            mask = price_background_mask(price_image)
            if np.mean(mask > PRICE_BACKGROUND_SIMILARITY) < 0.3:
                continue
            self.items.append(item)
            price_images.append(price_image)

        if not self.items:
            return self.items
        counter_images = [item.crop(self.counter_area) for item in self.items]
        counters = self.counter_ocr.ocr(counter_images, direct_ocr=True)
        prices = self.price_ocr.ocr(price_images, direct_ocr=True)
        for item, counter, price in zip(self.items, counters, prices):
            item.count, item.total_count = counter
            item.price = price
            if item.count and price:
                item.name = self.match_template(item.image)
                item.tag = self.predict_tag(item.crop(self.tag_area))
                item.correct_name_and_cost(has_urpt=has_urpt)
                item.predict_genre()
        return self.items
