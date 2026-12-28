from module.coalition.assets import VERITAS_COALITION_CHECK, VERITAS_FROM_MAIN, VERITAS_FROM_MAIN_WHITE, VERITAS_GOTO_HOME
from module.ui.assets import BACK_ARROW, CAMPAIGN_MENU_GOTO_EVENT
from module.ui.page import Page, page_campaign_menu, page_main, page_main_white

# Keep the two routes separate even when ui_goto has to find its way back.
page_veritas = Page(VERITAS_COALITION_CHECK)
page_veritas_tw = Page(VERITAS_COALITION_CHECK)
page_main.link(button=VERITAS_FROM_MAIN, destination=page_veritas)
page_main_white.link(button=VERITAS_FROM_MAIN_WHITE, destination=page_veritas)
page_campaign_menu.link(button=CAMPAIGN_MENU_GOTO_EVENT, destination=page_veritas_tw)

for page in (page_veritas, page_veritas_tw):
    page.link(button=VERITAS_GOTO_HOME, destination=page_main)
    page.link(button=BACK_ARROW, destination=page_campaign_menu)

# Both entrances lead to the same screen.
EVENT_PAGES = (page_veritas,)
