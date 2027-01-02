import os

from module.coalition.coalition import Coalition
from module.config.config import TaskEnd
from module.logger import logger


class CoalitionSP(Coalition):
    def run(self, *args, **kwargs):
        folder = self.config.Campaign_Event
        if not os.path.isfile(f'./campaign/{folder}/sp.py'):
            logger.info(f'No SP stage in {folder}, skip')
            self.config.Scheduler_Enable = False
            self.config.task_stop()

        try:
            super().run(name='sp', total=1)
        except TaskEnd:
            # Catch task switch
            pass
        if self.run_count > 0:
            self.config.task_delay(server_update=True)
        else:
            self.config.task_stop()
