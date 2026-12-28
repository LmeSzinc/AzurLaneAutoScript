import re

from module.campaign.loader import CampaignLoader
from module.coalition.combat import CoalitionCombat
from module.exception import ScriptEnd, ScriptError
from module.logger import logger
from module.ui.page import page_campaign_menu


class CoalitionBase(CoalitionCombat):
    def run(self):
        """Run one coalition stage and return to the area selection screen."""
        if self.is_single_fight and self.config.Emotion_Fleet1Control == 'prevent_red_face':
            logger.warning('Single-fleet Boss Rush requires emotion > 30. '
                           'Forcing emotion control to prevent_yellow_face')
            self.config.override(Emotion_Fleet1Control='prevent_yellow_face')

        battles = self.config.COALITION_BATTLES if self.is_single_fight else 1
        self.emotion.check_reduce(battle=battles)

        self.enter_map()
        self.coalition_combat()
        return True

    def get_event_pt(self):
        ocr = self.pt_ocr()
        pt = 0
        for _ in self.loop(timeout=1.5):
            pt = ocr.ocr(self.device.image)
            # 999999 seems to be a default value, wait
            if pt not in [999999]:
                break
        else:
            logger.warning('Wait PT timeout, assume it is')

        return pt


class Coalition(CampaignLoader):
    campaign: CoalitionBase
    run_count: int
    run_limit: int

    def load_campaign(self, name, folder):
        # TC-3 -> tc3, area6-hard -> area6_hard.
        stage = re.sub(r'\s+', '', str(name)).lower().replace('_', '-')
        stage = re.sub(r'(?<=[a-z])-(?=\d+$)', '', stage)
        if not super().load_campaign(stage.replace('-', '_'), folder):
            return False

        self.campaign.config.override(
            Campaign_Event=folder,
            Campaign_Name=stage,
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

    def run(self, name='', folder='', fleet='', total=0):
        name = name or self.config.Campaign_Name
        folder = folder or self.config.Campaign_Event
        fleet = fleet or self.config.Coalition_Fleet
        if not folder or not fleet:
            raise ScriptError(f'Coalition arguments unfilled. name={name}, folder={folder}, fleet={fleet}')

        self.load_campaign(name, folder=folder)
        self.campaign.config.override(Coalition_Fleet=fleet)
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
                break
            self.campaign.ui_goto_event()
            self.campaign.coalition_ensure_mode(mode='battle')

            # End
            if self.triggered_stop_condition(pt_check=True):
                break

            # Run
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            try:
                self.campaign.run()
            except ScriptEnd as e:
                logger.hr('Script end')
                logger.info(str(e))
                break

            # After run
            self.run_count += 1
            if self.config.StopCondition_RunCount:
                self.config.StopCondition_RunCount -= 1
            # End
            if self.triggered_stop_condition(pt_check=True):
                break
            # Scheduler
            if self.config.task_switched():
                self.config.task_stop()


if __name__ == '__main__':
    self = Coalition('alas5', task='Coalition')
    self.image_file = r''
    # self.device.screenshot()
    self.load_campaign(self.config.Campaign_Name, folder=self.config.Campaign_Event)
    self.campaign.get_event_pt()
