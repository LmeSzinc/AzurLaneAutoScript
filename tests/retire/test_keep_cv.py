from unittest.mock import Mock

import pytest

from module.exception import GameStuckError
from module.retire import retirement


@pytest.fixture
def scroll(monkeypatch):
    scroll = Mock(edge_threshold=0.05, name='retire')
    monkeypatch.setattr(retirement, 'RETIRE_CONFIRM_SCROLL', scroll)
    return scroll


def test_keep_carrier_after_seventh_swipe(scroll):
    main = Mock()
    main._have_kept_cv = False
    main.retirement_get_common_rarity_cv = retirement.Retirement.retirement_get_common_rarity_cv.__get__(main)
    carrier = object()
    main.retirement_get_common_rarity_cv_in_page.side_effect = [None] * 12 + [carrier]
    scroll.cal_position.side_effect = [1, .93, .88, .83, .79, .72, .61, .52, .44, .36, .28]

    retirement.Retirement.keep_one_common_cv(main)

    main._retire_select_one.assert_called_once_with(carrier)
    assert main._have_kept_cv
    assert scroll.prev_page.call_count == 11
    assert main.device.click_record_remove.called


def test_no_carrier_at_top(scroll):
    main = Mock()
    main.retirement_get_common_rarity_cv_in_page.return_value = None
    scroll.cal_position.side_effect = [1, .5, .02]
    assert retirement.Retirement.retirement_get_common_rarity_cv(main) is None
    assert scroll.prev_page.call_count == 2


def test_stalled_scroll_does_not_confirm_retirement(scroll):
    main = Mock()
    main.retirement_get_common_rarity_cv_in_page.return_value = None
    scroll.cal_position.return_value = .52
    with pytest.raises(GameStuckError):
        retirement.Retirement.retirement_get_common_rarity_cv(main)
    assert scroll.prev_page.call_count <= 4
