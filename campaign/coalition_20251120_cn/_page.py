from module.coalition.assets import FROSTFALL_COALITION_CHECK
from module.ui.assets import BACK_ARROW, CAMPAIGN_MENU_GOTO_EVENT, GOTO_MAIN
from module.ui.page import Page, page_campaign_menu, page_main

page_coalition_legacy = Page(FROSTFALL_COALITION_CHECK)
page_coalition_legacy.link(button=GOTO_MAIN, destination=page_main)
page_coalition_legacy.link(button=BACK_ARROW, destination=page_campaign_menu)
page_campaign_menu.link(button=CAMPAIGN_MENU_GOTO_EVENT, destination=page_coalition_legacy)

EVENT_PAGES = (page_coalition_legacy,)
