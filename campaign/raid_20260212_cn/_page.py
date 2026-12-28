from module.ui.assets import CAMPAIGN_MENU_GOTO_EVENT, GOTO_MAIN, RAID_CHECK
from module.ui.page import Page, page_campaign_menu, page_main

# The entrance moved to the campaign menu before the raid title changed.
page_raid_menu = Page(RAID_CHECK)
page_raid_menu.link(button=GOTO_MAIN, destination=page_main)
page_campaign_menu.link(button=CAMPAIGN_MENU_GOTO_EVENT, destination=page_raid_menu)

EVENT_PAGES = (page_raid_menu,)
