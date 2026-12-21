import re
from difflib import SequenceMatcher

from module.base.decorator import cached_property
from module.event.assets import OCR_EVENT_TITLE
from module.event.base import EventBase
from module.exception import RequestHumanTakeover
from module.logger import logger
from module.ocr.ocr import Ocr
from module.ui.assets import CAMPAIGN_MENU_GOTO_EVENT
from module.ui.page import page_campaign_menu, page_event, page_sp
from module.war_archives.assets import WAR_ARCHIVES_CAMPAIGN_CHECK


def match_event_title(title, names, server):
    pattern = {
        'cn': r'^复刻',
        'en': r'\s+Rerun$',
        'jp': r'[（(]復刻[）)]$',
        'tw': r'^復刻',
    }[server]

    def normalize(text):
        text = re.sub(pattern, '', text.strip(), flags=re.IGNORECASE)
        return ''.join(char for char in text.casefold() if char.isalnum())

    title = normalize(title)
    matches = []
    for folder, name in names.items():
        name = normalize(name)
        prefix = title[:len(name)]
        # JP OCR omits some kanji, including both final characters of 高い塔の薔薇.
        if name and len(prefix) == len(name) and SequenceMatcher(None, name, prefix).ratio() >= 2 / 3:
            matches.append(folder)
    if len(matches) == 1:
        return matches[0]


class CapsuleEvent(EventBase):
    def __init__(self, config, device, events):
        super().__init__(config=config, device=device)
        self.events = events

    def _goto_selected_event(self):
        page = self.ui_get_current_page()
        if page in (page_event, page_sp):
            if not self.appear(WAR_ARCHIVES_CAMPAIGN_CHECK, offset=(20, 20)):
                return page
            self.ui_goto_main()
        self.ui_goto(page_campaign_menu)
        self.is_event_entrance_available()
        self.ui_click(CAMPAIGN_MENU_GOTO_EVENT, appear_button=page_campaign_menu.check_button,
                      check_button=[page_event.check_button, page_sp.check_button], additional=self.ui_additional)
        return page_event if self.ui_page_appear(page_event) else page_sp

    @cached_property
    def selected_event(self):
        """Read the selected map folder and its entrance page once per task."""
        if self.event_time_limit_triggered():
            self.config.task_stop()
        page = self._goto_selected_event()
        server = self.config.SERVER
        names = {folder: titles[server] for folder, titles in self.events.items()}
        lang = {'cn': 'cnocr', 'en': 'cnocr', 'jp': 'jp', 'tw': 'tw'}[server]
        # Read the first 400 UI units of the map title on CN, JP and TW, or 500 on EN.
        ocr = Ocr(OCR_EVENT_TITLE, lang=lang)
        for image in self.loop(timeout=3):
            title = ocr.ocr(image)
            folder = match_event_title(title, names, server)
            if folder:
                logger.info(f'Capsule Rerun: {title} -> {folder}')
                self.config.override(Campaign_Event=folder, MAP_EVENT_USE_SP_ENTRANCE=page == page_sp)
                return folder, page
        logger.critical(f'Cannot recognize the selected Capsule Rerun map on {page}')
        raise RequestHumanTakeover

    @property
    def event_folder(self):
        return self.selected_event[0]

    def run(self, name, folder=None, mode='normal', total=0):
        return self.run_stage(name, folder=self.event_folder, mode=mode, total=total)

    def handle_stage_name(self, name, folder=None, mode='normal'):
        return super().handle_stage_name(name, self.event_folder, mode=mode)

    def load_campaign(self, name, folder=None):
        if folder != self.event_folder:
            name, folder = self.handle_stage_name(name)
        return super().load_campaign(name, folder=folder)
