from module.base.button import Button
from module.campaign.assets import EVENT_20260417_DETAIL_CHECK, EVENT_20260417_ENTRANCE, EVENT_20260417_PT_ICON
from module.campaign.campaign_base import CampaignBase as CampaignBase_
from module.logger import logger
from module.ui.page import page_event, page_main
from ._page import page_beachside

EVENT_ANIMATION = Button(area=(49, 229, 119, 400), color=(118, 215, 240), button=(49, 229, 119, 400),
                         name='EVENT_ANIMATION')


class CampaignBase(CampaignBase_):
    @property
    def event_page(self):
        return page_event if self.config.SERVER == 'tw' else page_beachside

    def ui_goto_event(self):
        if self.config.SERVER == 'tw':
            return super().ui_goto_event()
        return super().ui_goto_event(source=page_main)

    def is_current_event(self):
        return self.appear(EVENT_20260417_PT_ICON, offset=(40, 20))

    def ui_additional(self):
        if self.config.SERVER != 'tw' and self.appear(EVENT_20260417_DETAIL_CHECK, offset=(30, 30), interval=3):
            self.device.click(EVENT_20260417_ENTRANCE)
            return True
        return super().ui_additional()

    @staticmethod
    def _campaign_ocr_result_process(result):
        result = CampaignBase_._campaign_ocr_result_process(result)
        if result in ['ysp', 'usp', 'vsp']:
            result = 'sp'
        return result

    def is_event_animation(self):
        """
        Animation in events after cleared an enemy.

        Returns:
            bool: If animation appearing.
        """
        appear = self.appear(EVENT_ANIMATION)
        if appear:
            logger.info('DOA animation, waiting')
        return appear

    def event_animation_end(self):
        if not self.appear(EVENT_ANIMATION):
            return False
        # wait until EVENT_ANIMATION closed
        for _ in self.loop():
            if self.is_event_animation():
                continue
            break
        # now in_map
        return True
