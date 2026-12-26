from unittest.mock import Mock

import pytest

from module.guild import logistics


@pytest.mark.parametrize('purchase, funded, clicks', [
    (True, False, 2),
    (True, True, 2),
    (False, True, 1),
])
def test_supply_does_not_block_other_logistics(monkeypatch, purchase, funded, clicks):
    monkeypatch.setattr(logistics, 'Timer', Mock())
    main = Mock()
    main.device.screenshot.side_effect = [None] * 10
    main._is_in_guild_logistics.return_value = True
    main._handle_guild_fleet_mission_start.return_value = False
    main._guild_logistics_mission_available.return_value = False
    main._guild_exchange.return_value = False
    main.info_bar_count.return_value = 0
    state = ['buy' if purchase else 'claim']

    def click(button):
        assert button is logistics.GUILD_SUPPLY
        state[0] = 'prompt' if state[0] == 'buy' else 'reward'

    def transition(before, after):
        def handle(*args, **kwargs):
            if state[0] != before:
                return False
            state[0] = after
            return True
        return handle

    main.device.click.side_effect = click
    main.handle_popup_confirm.side_effect = transition('prompt', 'claim' if funded else 'buy')
    main.handle_popup_cancel.side_effect = transition('prompt', 'buy')
    main.appear_then_click.side_effect = transition('reward', 'done')
    main._guild_logistics_supply_available.side_effect = lambda: state[0] in ('buy', 'claim')

    assert logistics.GuildLogistics._guild_logistics_collect(main)
    assert state[0] == ('done' if funded else 'buy')
    assert main.device.click.call_count == clicks
    main._guild_logistics_mission_available.assert_called_once()
    main._guild_exchange.assert_called_once()
