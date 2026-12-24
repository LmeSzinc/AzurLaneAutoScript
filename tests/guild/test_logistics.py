from unittest.mock import Mock

import pytest

from module.guild.logistics import GUILD_MISSION, GUILD_SUPPLY, GuildLogistics


@pytest.mark.parametrize('confirmations, expected_clicks', [
    (0, 1),   # Member claims the supply
    (1, 2),   # Officer buys, confirms and then claims
    (99, 3),  # Insufficient funds, purchase stays available
])
def test_supply_does_not_block_logistics(monkeypatch, confirmations, expected_clicks):
    guild = Mock()
    guild._handle_guild_fleet_mission_start.return_value = False
    guild._is_in_guild_logistics.return_value = True
    guild.appear_then_click.return_value = False
    guild.info_bar_count.return_value = 0
    guild._guild_exchange.return_value = False

    clicks = []
    guild.device.click.side_effect = clicks.append
    guild._guild_logistics_supply_available.side_effect = lambda: clicks.count(GUILD_SUPPLY) <= confirmations
    guild._guild_logistics_mission_available.side_effect = lambda: GUILD_MISSION not in clicks
    confirmed = 0

    def confirm(name):
        nonlocal confirmed
        if confirmed < min(confirmations, clicks.count(GUILD_SUPPLY)):
            confirmed += 1
            return True
        return False

    guild.handle_popup_confirm.side_effect = confirm
    # Advance the real timers by a quarter second per screenshot.
    def screenshot():
        assert guild.device.screenshot.call_count < 40, 'Guild logistics did not finish'

    guild.device.screenshot.side_effect = screenshot
    monkeypatch.setattr('module.base.timer.time', lambda: 1 + guild.device.screenshot.call_count / 4)

    assert GuildLogistics._guild_logistics_collect(guild)
    assert clicks == [GUILD_SUPPLY] * expected_clicks + [GUILD_MISSION]
    assert confirmed == min(confirmations, expected_clicks)
    guild._guild_exchange.assert_called_once_with()
