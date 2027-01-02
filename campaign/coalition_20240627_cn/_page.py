from module.coalition.assets import (COALITION_ACADEMY_BACK, COALITION_ACADEMY_CAMPAIGN_CHECK,
                                     COALITION_ACADEMY_GOTO_CAMPAIGN, COALITION_ACADEMY_HOME,
                                     COALITION_ACADEMY_MAIN_CHECK)
from module.ui.assets import CAMPAIGN_MENU_GOTO_EVENT
from module.ui.page import Page, page_campaign_menu, page_main

page_little_academy_menu = Page(COALITION_ACADEMY_MAIN_CHECK)
page_little_academy = Page(COALITION_ACADEMY_CAMPAIGN_CHECK)
page_campaign_menu.link(button=CAMPAIGN_MENU_GOTO_EVENT, destination=page_little_academy)
page_little_academy_menu.link(button=COALITION_ACADEMY_HOME, destination=page_main)
page_little_academy_menu.link(button=COALITION_ACADEMY_GOTO_CAMPAIGN, destination=page_little_academy)
page_little_academy.link(button=COALITION_ACADEMY_HOME, destination=page_main)
page_little_academy.link(button=COALITION_ACADEMY_BACK, destination=page_little_academy_menu)

EVENT_PAGES = (page_little_academy_menu, page_little_academy)
