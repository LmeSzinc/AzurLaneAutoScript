from module.coalition.assets import HORROR_COALITION_CHECK
from module.ui.assets import BACK_ARROW, CAMPAIGN_MENU_GOTO_EVENT, GOTO_MAIN
from module.ui.page import Page, page_campaign_menu, page_main

page_horror = Page(HORROR_COALITION_CHECK)
page_horror.link(button=GOTO_MAIN, destination=page_main)
page_horror.link(button=BACK_ARROW, destination=page_campaign_menu)
page_campaign_menu.link(button=CAMPAIGN_MENU_GOTO_EVENT, destination=page_horror)

EVENT_PAGES = (page_horror,)
