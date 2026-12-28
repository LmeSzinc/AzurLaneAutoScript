from module.coalition.assets import NEONCITY_COALITION_CHECK, NEONCITY_UI_BACK, NEONCITY_UI_HOME
from module.ui.assets import CAMPAIGN_MENU_GOTO_EVENT
from module.ui.page import Page, page_campaign_menu, page_main

page_neoncity = Page(NEONCITY_COALITION_CHECK)
page_neoncity.link(button=NEONCITY_UI_HOME, destination=page_main)
page_neoncity.link(button=NEONCITY_UI_BACK, destination=page_campaign_menu)
page_campaign_menu.link(button=CAMPAIGN_MENU_GOTO_EVENT, destination=page_neoncity)

EVENT_PAGES = (page_neoncity,)
