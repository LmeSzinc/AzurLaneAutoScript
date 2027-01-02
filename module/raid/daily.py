import re

from module.base.filter import Filter
from module.campaign.stage import map_files
from module.logger import logger
from module.raid.run import RaidRun
from module.reward.reward import Reward


class RaidStage:
    def __init__(self, name):
        self.name = name

    def __str__(self):
        return self.name


STAGE_FILTER = Filter(regex=re.compile(r'(\w+)'), attr=['name'])


class RaidDaily(RaidRun):
    def run(self, folder=''):
        """
        Args:
            folder (str): Raid folder under campaign, such as 'raid_20200624_cn'
        """
        folder = folder or self.config.Campaign_Event
        stages = [RaidStage(name) for name in map_files(folder)]
        STAGE_FILTER.load(self.config.RaidDaily_StageFilter)
        stages = STAGE_FILTER.apply(stages)
        # Claim the tickets earned in the other difficulties before running EX.
        stages.sort(key=lambda stage: stage.name == 'ex')

        for stage in stages:
            if self.campaign is not None:
                # Reload the previous stage's saved emotion and timestamp before copying the config.
                self.config.update()
            self.load_campaign(stage.name, folder=folder)
            if stage.name == 'ex':
                self.campaign.ui_goto_main()
                Reward(self.config, self.device).reward_mission(
                    daily=self.config.Reward_CollectMission, weekly=False)
            self.campaign.ui_goto_event()
            logger.hr(stage.name, level=1)
            if stage.name == 'ex':
                remain = self.get_remain()
                if remain > 0:
                    self.run_stage(total=remain)
                continue

            for _ in range(15):
                if self.get_remain() <= 0:
                    break
                self.run_stage(total=1)

        self.config.task_delay(server_update=True)
