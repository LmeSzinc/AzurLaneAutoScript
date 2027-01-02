from module.base.timer import Timer
from module.coalition.assets import BOSS_SINGLE_PREPARATION_EXIT, RPG_EASY, RPG_GOTO_STAGE, RPG_GOTO_STORY
from module.coalition.coalition import CoalitionBase
from module.logger import logger
from module.raid.assets import RAID_FLEET_PREPARATION, RAID_REWARDS
from module.raid.combat import RaidCombat
from module.ui.switch import Switch
from ._page import page_rpg, page_rpg_city


class Config:
    COALITION_BATTLES = 1


class CampaignBase(CoalitionBase, RaidCombat):
    event_page = page_rpg
    fleet_preparation_button = RAID_FLEET_PREPARATION
    fleet_preparation_exit = BOSS_SINGLE_PREPARATION_EXIT

    def ui_additional(self):
        if super().ui_additional():
            return True
        if page_rpg_city.parent is None and self.ui_page_appear(page_rpg_city, interval=5):
            self.device.click(page_rpg_city.links[page_rpg])
            return True
        return False

    def coalition_ensure_mode(self, mode='battle'):
        # The button shows the mode it switches to.
        mode_switch = Switch('CoalitionMode', offset=(30, 30))
        mode_switch.add_state('story', RPG_GOTO_STAGE)
        mode_switch.add_state('battle', RPG_GOTO_STORY)
        mode_switch.set(mode, main=self)
        if mode == 'story':
            return

        # All five entrances are visible at the right edge of the map.
        interval = Timer(1)
        for _ in self.loop(timeout=12):
            if self.appear(RPG_EASY, offset=(10, 10)):
                if self.appear(self.ENTRANCE, offset=(10, 10)):
                    logger.info(f'RPG map at rightmost position, found {self.ENTRANCE}')
                    return
                continue

            if self.handle_story_skip():
                continue
            if self.handle_get_items():
                continue
            if interval.reached():
                self.device.swipe_vector((-900, 0), box=(0, 130, 1280, 440))
                interval.reset()

        logger.warning(f'Unable to locate {self.ENTRANCE} on the RPG map')
        self.config.task_delay(success=False)
        self.config.task_stop()

    def get_event_pt(self):
        # The map shows kingdom coins, not cumulative adventure EXP.
        return 0

    def rpg_expected_end(self):
        if self.appear_then_click(RAID_REWARDS, offset=(30, 30), interval=3):
            return False
        return self.in_coalition()

    def coalition_combat(self):
        # BossSingle returns to the map after a single battle.
        self.combat(balance_hp=False, expected_end=self.rpg_expected_end)
