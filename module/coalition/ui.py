from module.base.timer import Timer
from module.coalition.assets import EMPTY_FLAGSHIP, EMPTY_VANGUARD, FLEET_NOT_PREPARED
from module.combat.assets import BATTLE_PREPARATION
from module.combat.combat import Combat
from module.exception import RequestHumanTakeover
from module.logger import logger
from module.ui.assets import BACK_ARROW
from module.ui.switch import Switch


class CoalitionUI(Combat):
    fleet_buttons = None
    fleet_preparation_button = None
    fleet_preparation_exit = None

    @property
    def is_single_fight(self):
        """Whether the stage supports fleet selection and uses one fleet for all battles."""
        return bool(self.fleet_buttons) and self.config.Coalition_Fleet == 'single'

    def in_coalition(self):
        return self.ui_page_appear(self.event_page, offset=(20, 20))

    def coalition_set_fleet(self):
        """
        Returns:
            bool: If clicked

        Pages:
            in: FLEET_PREPARATION
        """
        mode = self.config.Coalition_Fleet
        single, multi = self.fleet_buttons
        fleet_switch = Switch('FleetMode', is_selector=True, offset=0)  # No offset for color match
        fleet_switch.add_state('single', single)
        fleet_switch.add_state('multi', multi)

        return fleet_switch.set(mode, main=self)

    def handle_fleet_preparation(self):
        if not self.fleet_buttons:
            return

        self.coalition_set_fleet()

        if self.appear(FLEET_NOT_PREPARED, offset=(20, 20)):
            logger.critical('FLEET_NOT_PREPARED')
            logger.critical('Please prepare you fleets before running coalition battles')
            raise RequestHumanTakeover
        if self.appear(EMPTY_FLAGSHIP, offset=(20, 20)):
            logger.critical('EMPTY_FLAGSHIP, Please prepare you fleets before running coalition battles')
            raise RequestHumanTakeover
        if self.appear(EMPTY_VANGUARD, offset=(20, 20)):
            logger.critical('EMPTY_VANGUARD, Please prepare you fleets before running coalition battles')
            raise RequestHumanTakeover

    def handle_coalition_additional(self, exiting=False):
        """Handle an extra screen between stage selection and fleet preparation."""
        return False

    def ui_additional(self):
        # Navigation may resume on a previous sortie's preparation screen.
        if self.handle_coalition_additional(exiting=True):
            return True
        if self.fleet_preparation_exit and self.appear(self.fleet_preparation_button, offset=(20, 20), interval=3):
            logger.info(f'{self.fleet_preparation_button} -> {self.fleet_preparation_exit}')
            self.device.click(self.fleet_preparation_exit)
            return True
        if self.appear(BATTLE_PREPARATION, offset=(20, 20), interval=3):
            self.device.click(BACK_ARROW)
            return True
        return super().ui_additional()

    def enter_map(self):
        """
        Pages:
            in: in_coalition
            out: BATTLE_PREPARATION
        """
        button = self.ENTRANCE
        fleet_preparation = self.fleet_preparation_button
        campaign_timer = Timer(5)
        fleet_timer = Timer(5)
        campaign_click = 0
        additional_click = 0
        fleet_click = 0

        for _ in self.loop():
            # Check errors
            if campaign_click > 5:
                logger.critical(f"Failed to enter {button}, too many click on {button}")
                logger.critical("Possible reason #1: You haven't cleared previous stage to unlock the stage.")
                raise RequestHumanTakeover
            if additional_click > 5:
                logger.critical(f'Failed to enter {self.config.Campaign_Name}, stuck before fleet preparation')
                raise RequestHumanTakeover
            if fleet_click > 5:
                logger.critical(f"Failed to enter {button}, too many click on FLEET_PREPARATION")
                logger.critical("Possible reason #1: "
                                "Your fleets haven't satisfied the stat restrictions of this stage.")
                logger.critical("Possible reason #2: "
                                "This stage can only be farmed once a day, "
                                "but it's the second time that you are entering")
                raise RequestHumanTakeover

            # End
            if self.appear(BATTLE_PREPARATION, offset=(20, 20)):
                break

            if self.handle_guild_popup_cancel():
                continue

            # Enter campaign
            if campaign_timer.reached() and self.in_coalition():
                self.device.click(button)
                campaign_click += 1
                campaign_timer.reset()
                continue
            if self.handle_coalition_additional():
                additional_click += 1
                continue

            # Fleet preparation
            if fleet_timer.reached() and self.appear(fleet_preparation, offset=(20, 50)):
                self.handle_fleet_preparation()
                self.device.click(fleet_preparation)
                fleet_click += 1
                fleet_timer.reset()
                campaign_timer.reset()
                continue

            # Auto search continue
            if self.handle_auto_search_continue():
                campaign_timer.reset()
                continue

            # Retire
            if self.handle_retirement():
                continue

            # Emotion
            if self.handle_combat_low_emotion():
                continue

            # Urgent commission
            if self.handle_urgent_commission(drop=None):
                continue

            # Story skip
            if self.handle_story_skip():
                campaign_timer.reset()
                continue

            # Auto confirm
            if self.handle_combat_automation_confirm():
                continue

            # 2026.01.22 coalition FASHION adds popup to load fleet from previous fleet
            # coalition does not allow low emotion battle, so clicking any popup confirm should be safe
            if self.handle_popup_confirm('COALITION'):
                continue
