import copy
from importlib import import_module

from module.campaign.campaign_event import CampaignEvent
from module.campaign.stage import event_stage_names
from module.exception import RequestHumanTakeover
from module.logger import logger


class CampaignLoader(CampaignEvent):
    folder: str
    name: str
    stage: str
    module = None
    campaign = None

    def load_campaign(self, name, folder='campaign_main'):
        """Load the campaign and its optional stage settings. Return True on a new load."""
        if self.campaign is not None and (folder, name) == (self.folder, self.name):
            return False

        module = None
        if name.isidentifier() and name != 'campaign_base' and not name.startswith('_'):
            try:
                module = import_module('.' + name, f'campaign.{folder}')
            except ModuleNotFoundError as e:
                # A missing dependency inside a campaign must still surface.
                if e.name not in (f'campaign.{folder}', f'campaign.{folder}.{name}'):
                    raise

        if module is None:
            logger.warning(f'Map file not found: campaign.{folder}.{name}')
            stages = event_stage_names(folder)
            if stages:
                if folder.startswith(('raid_', 'coalition_')) and self.config.task.command in ('Raid', 'Coalition'):
                    logger.warning(f'Disable {self.config.task.command}. Choose a stage in {folder}: {stages}')
                    self.config.Scheduler_Enable = False
                    self.config.task_stop()
                logger.warning(f'Available stages: {stages}')
            logger.critical(f'Possible reason #1: This event ({folder}) does not have {name}')
            logger.critical('Possible reason #2: You are using an old Alas, please check for updates')
            raise RequestHumanTakeover

        config = copy.deepcopy(self.config)
        if hasattr(module, 'Config'):
            config.merge(module.Config())
        self.campaign = module.Campaign(config=config, device=self.device)
        self.module = module
        self.name = name
        self.folder = folder
        self.stage = '-'.join(name.split('_')[1:3]) if folder.startswith('campaign_') else name
        return True
