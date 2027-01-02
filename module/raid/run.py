from module.base.timer import Timer
from module.campaign.loader import CampaignLoader
from module.exception import ScriptEnd, ScriptError
from module.logger import logger
from module.raid.assets import RAID_REWARDS
from module.raid.raid import Raid
from module.ui.page import page_campaign_menu


class RaidRun(CampaignLoader):
    campaign: Raid
    run_count: int
    run_limit: int

    def load_campaign(self, name, folder):
        if not super().load_campaign(name, folder):
            return False

        self.campaign.config.override(
            Campaign_Event=folder,
            Campaign_Name=name,
            Campaign_UseAutoSearch=False,
            Fleet_FleetOrder='fleet1_all_fleet2_standby',
        )
        return True

    def triggered_stop_condition(self, oil_check=False, pt_check=False, coin_check=False):
        """
        Returns:
            bool: If triggered a stop condition.
        """
        # Run count limit
        if self.run_limit and self.config.StopCondition_RunCount <= 0:
            logger.hr('Triggered stop condition: Run count')
            self.config.StopCondition_RunCount = 0
            self.config.Scheduler_Enable = False
            return True
        # Oil limit
        if oil_check:
            if self.campaign.get_oil() < max(500, self.config.StopCondition_OilLimit):
                logger.hr('Triggered stop condition: Oil limit')
                self.config.task_delay(minute=(120, 240))
                return True
        # Event limit
        if pt_check and self.campaign.event_pt_limit_triggered():
            logger.hr('Triggered stop condition: Event PT limit')
            return True
        # TaskBalancer
        if coin_check and self.config.TaskBalancer_Enable:
            if self.campaign.triggered_task_balancer():
                logger.hr('Triggered stop condition: Coin limit')
                self.handle_task_balancer()
                return True

        return False

    def get_remain(self, skip_first_screenshot=True):
        """
        Args:
            skip_first_screenshot (bool):

        Returns:
            int:
        """
        ocr = self.campaign.raid_ocr()
        confirm_timer = Timer(0.3, count=0)
        prev = 30
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                self.device.screenshot()

            result = ocr.ocr(self.device.image)
            if self.name == 'ex':
                remain = result
            else:
                remain, _, _ = result
            logger.attr(f'{self.name.capitalize()} Remain', remain)

            if self.appear_then_click(RAID_REWARDS, offset=(30, 30), interval=3):
                confirm_timer.reset()
                continue

            # End
            if remain == prev:
                if confirm_timer.reached():
                    break
            else:
                confirm_timer.reset()

            prev = remain

        return remain

    def run(self, name='', folder='', total=0):
        """
        Args:
            name (str): Stage file name without extension, such as 'hard'
            folder (str): Raid folder under campaign, such as 'raid_20200624_cn'
            total (int): Total run count
        """
        name = name or self.config.Campaign_Name
        folder = folder or self.config.Campaign_Event
        if not folder:
            raise ScriptError(f'RaidRun arguments unfilled. name={name}, folder={folder}')

        self.load_campaign(str(name).strip().lower(), folder=folder)
        return self.run_stage(total=total)

    def run_stage(self, total=0):
        """Run the loaded stage, including repeated runs from RaidDaily."""
        self.run_count = 0
        self.run_limit = self.config.StopCondition_RunCount
        while 1:
            # End
            if total and self.run_count == total:
                break
            if self.event_time_limit_triggered():
                self.config.task_stop()

            # Log
            logger.hr(self.campaign.config.campaign_name, level=2)
            if self.config.StopCondition_RunCount > 0:
                logger.info(f'Count remain: {self.config.StopCondition_RunCount}')
            else:
                logger.info(f'Count: {self.run_count}')

            # UI ensure
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            self.campaign.ui_ensure(page_campaign_menu)
            if self.triggered_stop_condition(oil_check=True, coin_check=self.run_count >= 1):
                self.config.task_stop()
            self.campaign.ui_goto_event()

            # Check tickets for the EX stage
            if self.name == 'ex' and not self.get_remain():
                logger.info('Triggered stop condition: No raid tickets for EX')
                if self.config.task.command == 'Raid':
                    with self.config.multi_set():
                        self.config.StopCondition_RunCount = 0
                        self.config.Scheduler_Enable = False
                break

            # End
            if self.triggered_stop_condition(pt_check=True):
                self.config.task_stop()

            # Run
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            try:
                self.campaign.run()
            except ScriptEnd as e:
                logger.hr('Script end')
                logger.info(str(e))
                # Preserve the recovery delay instead of continuing RaidDaily's stage loop.
                self.config.task_stop()

            # After run
            self.run_count += 1
            if self.config.StopCondition_RunCount:
                self.config.StopCondition_RunCount -= 1
            # End
            if self.triggered_stop_condition():
                break
            # Scheduler
            if self.config.task_switched():
                self.config.task_stop()
