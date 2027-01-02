from module.coalition.assets import HOSPITAL_CHECK
from module.ui.assets import CAMPAIGN_MENU_GOTO_EVENT
from module.ui.page import Page, page_campaign_menu, page_main
from module.ui_white.assets import GOTO_MAIN_WHITE

page_hospital = Page(HOSPITAL_CHECK)
page_hospital.link(button=HOSPITAL_CHECK, destination=page_campaign_menu)
page_hospital.link(button=GOTO_MAIN_WHITE, destination=page_main)
page_campaign_menu.link(button=CAMPAIGN_MENU_GOTO_EVENT, destination=page_hospital)

EVENT_PAGES = (page_hospital,)
