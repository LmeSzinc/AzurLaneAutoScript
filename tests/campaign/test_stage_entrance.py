from types import SimpleNamespace
from unittest.mock import Mock, call

from module.campaign.campaign_ui import CampaignUI


def test_mode_switch_resolves_each_click_from_the_current_stage_list():
    campaign = object.__new__(CampaignUI)
    campaign.config = SimpleNamespace(MAP_HAS_MODE_SWITCH=True)
    campaign.device = SimpleNamespace(image=None)
    campaign.is_in_stage_page = lambda: campaign.device.image is not None
    campaign.appear_then_click = Mock(return_value=True)

    def scan(image):
        campaign.stage_entrance = image

    campaign._get_stage_name = scan
    target = SimpleNamespace(name='a2')
    hard_icon, normal_icon = Mock(), Mock()

    campaign.device.image = {'c2': hard_icon}
    assert campaign._click_stage_entrance(target)
    campaign.device.image = None
    assert not campaign._click_stage_entrance(target)
    campaign.device.image = {'a1': Mock()}
    assert not campaign._click_stage_entrance(target)
    campaign.device.image = {'a2': normal_icon}
    assert campaign._click_stage_entrance(target)

    assert campaign.appear_then_click.call_args_list == [call(hard_icon), call(normal_icon)]
    assert hard_icon.name == normal_icon.name == 'a2'
