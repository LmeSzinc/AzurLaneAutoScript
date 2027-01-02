from module.coalition.assets import FASHION_COALITION_CHECK
from module.ui.assets import BACK_ARROW, CAMPAIGN_MENU_GOTO_EVENT, GOTO_MAIN
from module.ui.page import Page, page_campaign_menu, page_main

page_fashion = Page(FASHION_COALITION_CHECK)
page_fashion.link(button=GOTO_MAIN, destination=page_main)
page_fashion.link(button=BACK_ARROW, destination=page_campaign_menu)
page_campaign_menu.link(button=CAMPAIGN_MENU_GOTO_EVENT, destination=page_fashion)

EVENT_PAGES = (page_fashion,)
