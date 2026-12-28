from module.campaign.assets import EVENT_20201126_DETAIL, EVENT_20201126_DETAIL_WHITE, EVENT_20201126_ENTRANCE_TEMP
from module.ui.page import Page, page_event, page_main, page_main_white

page_vacation_lane = Page(page_event.check_button)
page_main.link(button=EVENT_20201126_DETAIL, destination=page_vacation_lane)
page_main_white.link(button=EVENT_20201126_DETAIL_WHITE, destination=page_vacation_lane)

# TW enters the rerun directly from the main screen.
page_vacation_lane_tw = Page(page_event.check_button)
page_main.link(button=EVENT_20201126_ENTRANCE_TEMP, destination=page_vacation_lane_tw)
page_main_white.link(button=EVENT_20201126_ENTRANCE_TEMP, destination=page_vacation_lane_tw)
