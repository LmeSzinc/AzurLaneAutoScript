from module.ui.assets import BACK_ARROW, CAMPAIGN_MENU_GOTO_EVENT, GOTO_MAIN, RAID_CHECK_20260827
from module.ui.page import Page, page_campaign_menu, page_main

page_raid = Page(RAID_CHECK_20260827)
page_raid.link(button=GOTO_MAIN, destination=page_main)
page_raid.link(button=BACK_ARROW, destination=page_campaign_menu)
page_campaign_menu.link(button=CAMPAIGN_MENU_GOTO_EVENT, destination=page_raid)

EVENT_PAGES = (page_raid,)
