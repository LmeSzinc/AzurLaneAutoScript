from module.coalition.assets import RPG_BACK, RPG_CHECK, RPG_HOME, RPG_LEAVE_CITY
from module.ui.assets import CAMPAIGN_MENU_GOTO_EVENT
from module.ui.page import Page, page_campaign_menu, page_main

# RPG_CHECK matches both states of the battle/story switch.
page_rpg = Page(RPG_CHECK)
page_rpg_city = Page(RPG_LEAVE_CITY)
page_campaign_menu.link(button=CAMPAIGN_MENU_GOTO_EVENT, destination=page_rpg)
page_rpg.link(button=RPG_HOME, destination=page_main)
page_rpg.link(button=RPG_BACK, destination=page_campaign_menu)
page_rpg_city.link(button=RPG_LEAVE_CITY, destination=page_rpg)
page_rpg_city.link(button=RPG_HOME, destination=page_main)

EVENT_PAGES = (page_rpg, page_rpg_city)
