from copy import copy

from module.base.decorator import del_cached_property
from module.logger import logger
from module.shop.assets import NAV_EVENT
from module.shop_event.assets import NO_NAV_EVENT_CHECK
from module.shop_event.clerk import SHOP_COLUMNS, EventShopClerk, ItemNotFoundError
from module.shop_event.item import UR_SHIP_PRICES_IN_URPT
from module.shop_event.selector import EVENT_SHOP_PRESET_FILTER, FILTER


class EventShop(EventShopClerk):
    pt = 0
    urpt = 0

    @property
    def shop_filter(self):
        preset = self.config.EventShop_PresetFilter
        if preset == 'custom':
            return self.config.EventShop_CustomFilter
        return EVENT_SHOP_PRESET_FILTER[preset]

    def shop_currency(self):
        self.pt = self.event_shop_get_pt()
        self.urpt = self.event_shop_get_urpt() if self.event_shop_has_urpt else 0
        return self.pt

    @staticmethod
    def _split_urpt_items(items):
        normal = []
        ships = {}
        token = coin = None
        for item in items:
            if item.name == 'ShipUR':
                ships.setdefault(item.price, item)
            elif item.name == 'URpt':
                token = token or item
            elif item.cost == 'URpt' and item.name == 'Coin':
                coin = item
            else:
                normal.append(item)
        return normal, ships, token, coin

    def _ur_ship_target(self, ships):
        """
        Args:
            ships (dict[int, EventShopItem]): Available ships by URpt price.

        Returns:
            tuple[EventShopItem or None, int]: Next ship and total URpt needed.
        """
        target = self.config.EventShop_BuyURShip
        if not ships or not target:
            return None, 0

        # NPC shops show the second copy only after the first purchase.
        first, second = UR_SHIP_PRICES_IN_URPT
        if first in ships and (ships[first].next_item or second in ships):
            return ships[first], first if target == 1 else first + second
        if target == 1:
            return None, 0
        ship = ships[min(ships)]
        return ship, ship.price

    def _urpt_budget(self, ship, token, urpt_needed):
        """
        Returns:
            tuple[int, int]: URpt to exchange now and PT to reserve for later.
        """
        missing = urpt_needed - self.urpt
        if missing <= 0 or not token:
            return 0, 0
        if not self.is_event_ended:
            return 0, min(missing, token.count) * token.price

        affordable = self.calculate_affordable_amount(token, self.pt)
        if missing > affordable:
            # Fund only the next ship when both are out of reach.
            missing = ship.price - self.urpt
        return (missing, 0) if 0 < missing <= affordable else (0, 0)

    def calculate_affordable_amount(self, item, available_pt):
        balance = {'pt': available_pt, 'URpt': self.urpt}.get(item.cost, 0)
        amount = min(item.count, balance // item.price)
        if amount > 0 and item.name == 'Oil':
            oil = self.get_oil()
            amount = min(amount, (25000 - oil) // 1000)
        return amount

    def shop_get_filtered_item(self, items, reserved_pt=0, urpt_items=()):
        normal, candidates = [], []
        for item in items:
            if self.config.EventShop_UnlockSSRShip and item.is_unobtained_ssr:
                if self.is_event_ended:
                    candidates.append(item)
                else:
                    reserved_pt += item.price
            else:
                normal.append(item)

        if reserved_pt:
            logger.attr('Pt_preserved', reserved_pt)

        FILTER.load(self.shop_filter)
        candidates.extend(FILTER.apply(normal))
        candidates.extend(urpt_items)
        available_pt = self.pt - reserved_pt
        for item in candidates:
            amount = self.calculate_affordable_amount(item, available_pt)
            if amount <= 0:
                if self.is_event_ended:
                    continue
                logger.info(f"Save pt for {item}, stop purchasing.")
                return None
            if item.is_ship:
                item.buy_amount = 1
            else:
                item.buy_amount = amount if amount < item.count else None
            return item
        return None

    def shop_get_item_to_buy(self, items):
        """Select the next offer in global priority order. A buy_amount of None means MAX."""
        if not self.event_shop_has_urpt:
            return self.shop_get_filtered_item(items)

        normal, ships, token, coin = self._split_urpt_items(items)
        ship, urpt_needed = self._ur_ship_target(ships)
        if not ship:
            surplus = [item for item in (token, coin) if item]
            return self.shop_get_filtered_item(normal, urpt_items=surplus)

        exchange, reserved_pt = self._urpt_budget(ship, token, urpt_needed)
        if exchange:
            token.buy_amount = exchange
            return token
        if self.urpt >= ship.price:
            ship.buy_amount = 1
            return ship
        return self.shop_get_filtered_item(normal, reserved_pt)

    def shop_prepare_items(self, goods):
        """Keep unavailable slots and link the offers unlocked by buying a ship."""
        first, second = UR_SHIP_PRICES_IN_URPT
        crystal = None
        for index, item in enumerate(goods):
            if not item.count:
                goods[index] = None
            elif item.is_locked_meta:
                crystal = item
                goods[index] = None
            elif self.is_npc_shop and item.name == 'ShipUR' and item.price == first:
                item.next_item = copy(item)
                item.next_item.price = second

        if crystal:
            for item in goods:
                if item and item.is_unobtained_ssr and item.total_count == 1:
                    item.next_item = crystal
                    break

    @staticmethod
    def shop_locate_item(sections, item):
        for goods, rows in sections:
            for index, offer in enumerate(goods):
                if offer is item:
                    return goods, rows, index
        raise ItemNotFoundError(f'Cannot locate {item} in event shop')

    @staticmethod
    def shop_update_items(goods, index, quantity):
        item = goods[index]
        item.count -= quantity
        if not item.count:
            goods[index] = item.next_item

    def shop_buy_one(self, goods, rows, index):
        item = goods[index]
        row, column = divmod(index, SHOP_COLUMNS)
        balance = self.pt if item.cost == 'pt' else self.urpt
        logger.hr(f'Buy {item}, amount: {item.buy_amount or item.count}', level=3)
        self.shop_buy_execute(item, rows[row], column)
        self.shop_currency()
        spent = balance - (self.pt if item.cost == 'pt' else self.urpt)
        quantity, remainder = divmod(spent, item.price)
        if remainder or not 0 < quantity <= (item.buy_amount or item.count):
            logger.error(f'Unexpected payment for {item}: {spent} {item.cost}')
            return False
        logger.info(f'Bought {quantity} x {item.name} for {spent} {item.cost}')
        self.shop_update_items(goods, index, quantity)
        return True

    def shop_buy_recover(self, index, failures, error):
        if failures == 1:
            logger.warning(f'{error}, rescan event shop {index}.')
            self.device.screenshot()
            return True
        if failures == 2:
            logger.warning(f'{error}, re-enter event shop {index}.')
            if self.event_shop_reenter(index):
                self.event_shop_load_ensure()
                return True
            logger.error(f'Failed to re-enter event shop {index}.')
        else:
            logger.error(f'Failed to buy in event shop {index} after re-entry: {error}')
        return False

    def shop_buy(self, index=1):
        self.event_shop_load_ensure()
        failures = 0
        while 1:
            try:
                sections = self.scan_all()
                for goods, _ in sections:
                    self.shop_prepare_items(goods)
                self.shop_currency()

                while 1:
                    items = [item for goods, _ in sections for item in goods if item]
                    item = self.shop_get_item_to_buy(items)
                    if not item:
                        return True
                    goods, rows, slot = self.shop_locate_item(sections, item)
                    if not self.shop_buy_one(goods, rows, slot):
                        return False
                    if self.is_npc_shop or item.is_ship:
                        # Buying a ship also refreshes the catch-up section.
                        for goods, _ in sections:
                            goods.sort(key=lambda offer: offer is None)
                    failures = 0
            except ItemNotFoundError as e:
                failures += 1
                if not self.shop_buy_recover(index, failures, e):
                    return False

    def shop_buy_tabs(self):
        count, navbar = self.event_shop_tab_count_and_navbar
        success = count > 0
        for index in range(1, count + 1):
            if count > 1 and not navbar.set(main=self, left=index):
                logger.error(f'Failed to switch to event shop {index}.')
                success = False
                continue
            if not self.shop_buy(index):
                success = False
            del_cached_property(self, 'is_npc_shop')
            del_cached_property(self, 'is_event_ended')
            del_cached_property(self, 'event_shop_has_urpt')
            del_cached_property(self, 'is_pt_reversed')
        del_cached_property(self, 'event_shop_tab_count_and_navbar')
        return success

    def run(self):
        self.ui_goto_shop()
        self.device.click_record_clear()
        if not self.shop_nav_250814.wait(main=self):
            logger.error('Shop navigation did not load.')
            self.config.task_delay(success=False, server_update=True)
            return False
        if self.appear(NO_NAV_EVENT_CHECK, offset=(5, 5)):
            logger.info('There is no event shop currently.')
            self.config.task_delay(server_update=True)
            return False

        self.shop_nav_250814.set(NAV_EVENT, main=self)
        success = self.shop_buy_tabs()
        if success:
            self.config.task_delay(server_update=True)
        else:
            self.config.task_delay(success=False, server_update=True)
        return success
