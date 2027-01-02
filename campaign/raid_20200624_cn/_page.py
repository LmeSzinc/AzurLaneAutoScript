from module.ui.assets import GOTO_MAIN, MAIN_GOTO_RAID, RAID_CHECK
from module.ui.page import Page, page_main, page_main_white
from module.ui_white.assets import MAIN_GOTO_RAID_WHITE

page_raid_legacy = Page(RAID_CHECK)
page_raid_legacy.link(button=GOTO_MAIN, destination=page_main)
page_main.link(button=MAIN_GOTO_RAID, destination=page_raid_legacy)
page_main_white.link(button=MAIN_GOTO_RAID_WHITE, destination=page_raid_legacy)

EVENT_PAGES = (page_raid_legacy,)
