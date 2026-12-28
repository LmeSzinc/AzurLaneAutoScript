import re
from datetime import datetime

from module.campaign.campaign_status import CampaignStatus
from module.coalition.assets import *
from module.config.config_updater import COALITIONS, EVENTS, GEMS_FARMINGS, RAIDS
from module.config.utils import DEFAULT_TIME
from module.logger import logger
from module.ui.assets import CAMPAIGN_MENU_GOTO_EVENT, CAMPAIGN_MENU_NO_EVENT
from module.ui.page import (page_campaign_menu, page_coalition, page_event, page_little_academy,
                            page_little_academy_menu, page_main, page_main_white, page_sp)
from module.war_archives.assets import WAR_ARCHIVES_CAMPAIGN_CHECK

EVENT_TASKS = EVENTS + RAIDS + COALITIONS + GEMS_FARMINGS


class CampaignEvent(CampaignStatus):
    event_page = page_event

    def get_capsule_event(self, folder):
        if folder not in ('event_20261008_cn', 'event_20261203_cn'):
            return None
        from importlib import import_module

        from module.event.capsule_rerun import CapsuleEvent

        campaign_base = import_module(f'campaign.{folder}.campaign_base')
        return CapsuleEvent(self.config, self.device, campaign_base.CAPSULE_RERUN_EVENTS)

    def _same_event_tasks(self):
        """Group tasks by the configured event, even when a rerun loads a different map."""
        command = self.config.task.command
        if command not in EVENT_TASKS:
            return []

        folder = self.config.cross_get(f'{command}.Campaign.Event')
        if not folder or folder == 'campaign_main':
            # A missing folder is not a shared event.
            return [command]

        return [task for task in EVENT_TASKS
                if self.config.cross_get(f'{task}.Campaign.Event') == folder]

    def _disable_tasks(self, tasks):
        """Apply the caller's stop scope within its multi_set block."""
        for task in tasks:
            if not self.config.is_task_enabled(task):
                continue
            if task in GEMS_FARMINGS:
                name = self.config.cross_get(f'{task}.Campaign.Name', default='2-4')
                if not self.stage_is_main(name):
                    logger.info(f'Reset {task} to 2-4')
                    self.config.cross_set(f'{task}.Campaign.Name', '2-4')
                    self.config.cross_set(f'{task}.Campaign.Event', 'campaign_main')
                continue

            logger.info(f'Disable task {task}')
            self.config.cross_set(f'{task}.Scheduler.Enable', False)

    def event_pt_limit_triggered(self):
        """
        Returns:
            bool:

        Pages:
            in: page_event or page_sp
        """
        # Some may use "100,000"
        limit = int(
            re.sub(r'[,.\'"，。]', '', str(self.config.EventGeneral_PtLimit))
        )
        command = self.config.task.command
        if limit <= 0 or command not in EVENT_TASKS:
            return False
        if command in GEMS_FARMINGS and self.stage_is_main(self.config.Campaign_Name):
            return False

        pt = self.get_event_pt()
        logger.attr('Event_PT_limit', f'{pt}/{limit}')
        if pt >= limit:
            logger.hr(f'Reach event PT limit: {limit}')
            with self.config.multi_set():
                self._disable_tasks(self._same_event_tasks())
            return True
        else:
            return False

    def event_time_limit_triggered(self):
        """
        Returns:
            bool:

        Pages:
            in: page_event or page_sp
        """
        limit = self.config.EventGeneral_TimeLimit
        command = self.config.task.command
        if command not in EVENT_TASKS or limit == DEFAULT_TIME:
            return False
        if command in GEMS_FARMINGS and self.stage_is_main(self.config.Campaign_Name):
            return False

        now = datetime.now().replace(microsecond=0)
        logger.attr('Event_time_limit', f'{now} -> {limit}')
        if now > limit:
            logger.hr(f'Reach event time limit: {limit}')
            with self.config.multi_set():
                self._disable_tasks(EVENT_TASKS)
                self.config.cross_set('EventGeneral.EventGeneral.TimeLimit', DEFAULT_TIME)
            return True
        else:
            return False

    def triggered_task_balancer(self):
        """
        Returns:
            bool: If triggered task_call
        Pages:
            in: page_event, page_sp or page_campaign_menu
        """
        if not self.is_balancer_task():
            return False

        coin = self.get_coin()
        if coin == 0:
            # Avoid wrong/zero OCR result
            logger.warning('Coin not found')
            return False
        if coin < self.config.TaskBalancer_CoinLimit:
            logger.hr('Reach Coin limit')
            return True
        return False

    def handle_task_balancer(self):
        self.config.task_delay(minute=5)
        next_task = self.config.TaskBalancer_TaskCall
        logger.hr(f'TaskBalancer triggered, switching task to {next_task}')
        self.config.task_call(next_task)
        self.config.task_stop()

    def _stop_unavailable_event(self):
        with self.config.multi_set():
            self._disable_tasks(self._same_event_tasks())
        self.config.task_stop()

    def is_current_event(self):
        """Override when concurrent events share page_event."""
        return True

    def event_button_appear(self, button) -> bool:
        """The banner changes with each event. Only its empty state is fixed."""
        if button is CAMPAIGN_MENU_GOTO_EVENT:
            return not self.appear(CAMPAIGN_MENU_NO_EVENT, offset=(20, 20))
        return self.appear(button, offset=(30, 30))

    def enter_event(self, destination, *alternatives) -> bool:
        """Click the link to destination. Capsule reruns can share it with another page."""
        source = self.ui_current
        page = page_main_white if source == page_main and self.ui_page_appear(page_main_white) else source
        button = page.links[destination]
        if not self.event_button_appear(button):
            logger.warning(f'Event entrance {button} missing on {page}')
            return False

        self.ui_click(
            button,
            check_button=lambda: not self.ui_page_appear(source),
            appear_button=lambda: self.ui_page_appear(source),
            additional=self.ui_additional,
            retry_wait=5,
            skip_first_screenshot=True,
        )

        for target in (destination, *alternatives):
            if self.ui_page_appear(target) and (target is page_sp or self.is_current_event()):
                self.ui_current = target
                return True

        logger.warning(f'Unable to reach {destination} from {source}')
        return False

    def ui_goto_event(self, source=page_campaign_menu):
        if self.event_page == page_event and getattr(self.config, 'MAP_EVENT_USE_SP_ENTRANCE', False):
            return self.ui_goto_sp()

        current = self.ui_get_current_page()
        # Different entrances can share the same map screen.
        if current.check_button is self.event_page.check_button:
            if current == page_event and self.appear(WAR_ARCHIVES_CAMPAIGN_CHECK, offset=(20, 20)):
                self.ui_goto_main()
            elif self.is_current_event():
                return True

        if self.ui_current != source:
            self.ui_goto(source)
        if not self.enter_event(self.event_page):
            self._stop_unavailable_event()
        return True

    def ui_goto_sp(self):
        if self.ui_get_current_page() == page_sp:
            if self.appear(WAR_ARCHIVES_CAMPAIGN_CHECK, offset=(20, 20)):
                self.ui_goto_main()
            else:
                return True
        if self.ui_current != page_campaign_menu:
            self.ui_goto(page_campaign_menu)
        if not self.enter_event(page_sp):
            self._stop_unavailable_event()
        return True

    def is_event_entrance_available(self):
        """
        Returns:
            bool: True if available

        Raises:
            TaskEnd: If unavailable
        """
        if self.appear(CAMPAIGN_MENU_NO_EVENT, offset=(20, 20)):
            logger.info('Event unavailable, disable task')
            tasks = EVENTS + RAIDS + COALITIONS + GEMS_FARMINGS
            self._disable_tasks(tasks)
            self.config.task_stop()
        else:
            logger.info('Event available')
            return True

    def ui_goto_coalition(self):
        """
        Little Academy opens from the sortie banner or the academy menu.
        The VERITAS entrance differs between game versions:
        - cn/en/jp: VERITAS is an event rerun, there is an entrance on page_main.
        - tw: VERITAS is the ongoing event, enter from page_campaign_menu.

        Pages:
            in: Any page
            out: page_coalition or page_little_academy
        """
        current = self.ui_get_current_page()
        if self.config.Campaign_Event == 'coalition_20240627':
            if current == page_little_academy:
                return True
            source = page_little_academy_menu if current == page_little_academy_menu else page_campaign_menu
            if current != source:
                self.ui_goto(source)
            button = source.links[page_little_academy]

            def appear_button():
                if source == page_campaign_menu:
                    return self.ui_page_appear(source) and self.is_event_entrance_available()
                return self.appear(button, offset=(30, 30))

            self.ui_click(button, check_button=page_little_academy.check_button, appear_button=appear_button,
                          additional=self.ui_additional, confirm_wait=0, retry_wait=5, skip_first_screenshot=True)
            self.ui_current = page_little_academy
            return True

        if current == page_coalition:
            logger.info('Already at page_coalition')
            return True

        # 2026.12.03 VERITAS coalition with rerun events
        if self.config.SERVER == 'tw':
            # the event entrance of page_campaign_menu leads to page_coalition
            self.ui_goto(page_campaign_menu)
            # Check event availability
            if not self.is_event_entrance_available():
                return False
            logger.hr('UI goto coalition', level=2)
            self.ui_click(
                appear_button=lambda :self.ui_page_appear(page_campaign_menu),
                click_button=CAMPAIGN_MENU_GOTO_EVENT,
                check_button=page_coalition.check_button,
                additional=self.ui_additional,
                offset=(20, 20),
            )
        else:
            # with event reruns, enter from the VERITAS entrance on page_main
            self.ui_goto_main()
            logger.hr('UI goto coalition', level=2)
            if self.appear(page_main_white.check_button, offset=(30, 30)):
                self.ui_click(
                    appear_button=lambda: self.ui_page_appear(page_main),
                    click_button=VERITAS_FROM_MAIN_WHITE,
                    check_button=page_coalition.check_button,
                    additional=self.ui_additional,
                    offset=(20, 20),
                )
            else:
                # expand search area of VERITAS_FROM_MAIN,
                # VERITAS_FROM_MAIN moves if rerun event is not selected
                self.ui_click(
                    click_button=VERITAS_FROM_MAIN,
                    check_button=page_coalition.check_button,
                    additional=self.ui_additional,
                    offset=(120, 20),
                )

        self.ui_current = page_coalition
        return True

    @staticmethod
    def stage_is_main(name) -> bool:
        """
        Predict if given stage name is a event

        Args:
            name (str): Such as `7-2`, `D3`
        """
        regex_main = re.compile(r'\d{1,2}[-_]\d')
        return bool(regex_main.search(name))
