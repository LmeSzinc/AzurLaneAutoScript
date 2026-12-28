from module.campaign.assets import EVENT_20221124_ENTRANCE
from module.ui.page import Page, page_campaign_menu, page_event

# Keep the side entrance separate from the concurrent event's banner.
page_ryza = Page(page_event.check_button)
page_campaign_menu.link(button=EVENT_20221124_ENTRANCE, destination=page_ryza)
