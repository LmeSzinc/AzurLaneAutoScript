from module.campaign.assets import EVENT_20260417_DETAIL, EVENT_20260417_DETAIL_WHITE
from module.ui.page import Page, page_event, page_main, page_main_white

page_beachside = Page(page_event.check_button)
page_main.link(button=EVENT_20260417_DETAIL, destination=page_beachside)
page_main_white.link(button=EVENT_20260417_DETAIL_WHITE, destination=page_beachside)
