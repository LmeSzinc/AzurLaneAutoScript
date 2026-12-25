"""Recipe stock scans end only at a recognized list boundary."""
from types import SimpleNamespace

import numpy as np
import pytest

from module.base.button import ButtonGrid
import module.island_handler.recipe as recipe_module
from module.island_handler.recipe import IslandRecipe, RECIPE_DELTA, RECIPE_SIZE


def page(recipe_ids, origin=(181, 114), has_next=False):
    return SimpleNamespace(stocks={recipe_id: recipe_id * 10 for recipe_id in recipe_ids},
                           origin=origin, has_next=has_next)


def make_recipe(pages):
    main = object.__new__(IslandRecipe)
    state = SimpleNamespace(index=0, next_calls=0, scans=[], grid_scans=[], clears=0,
                            drags=[], screenshots=0)

    def clear_clicks():
        state.clears += 1

    def screenshot():
        state.screenshots += 1

    def get_grid():
        state.grid_scans.append(state.index)
        origin, rows = main.device.image
        return ButtonGrid(origin=origin, delta=RECIPE_DELTA, button_shape=RECIPE_SIZE,
                          grid_shape=(1, len(rows)), name='RECIPE_GRID')

    def update_page():
        current = pages[state.index]
        main.device.image = (current.origin, tuple(current.stocks.items()))

    def stocks():
        state.scans.append(state.index)
        return [amount for _, amount in main.device.image[1]]

    def next_page():
        state.next_calls += 1
        state.index = min(state.index + 1, len(pages) - 1)
        update_page()

    main.device = SimpleNamespace(click_record_clear=clear_clicks, screenshot=screenshot,
                                  drag=lambda *args, **kwargs: state.drags.append(args))
    main.loop = lambda **kwargs: range(len(pages) + 3)
    main.appear = lambda button, **kwargs: button is recipe_module.ISLAND_RECIPE_AMOUNT_MAX
    main.get_recipe_grid = get_grid
    main.get_recipe_ids = lambda: [recipe_id for recipe_id, _ in main.device.image[1]]
    main.get_recipe_product_stocks = stocks
    main.image_color_count = lambda *args, **kwargs: pages[state.index].has_next
    main.next_recipe_page = next_page
    update_page()
    return main, state


def test_stock_scan_reads_the_bottom_page_before_stopping():
    pages = [page([1, 2, 3], has_next=True), page([3, 4, 5], (181, 162)),
             page([5, 6, 7, 8], (181, 71))]
    main, state = make_recipe(pages)

    assert main.scan_all_recipe_stocks() == {recipe_id: recipe_id * 10 for recipe_id in range(1, 9)}
    assert state.scans == [0, 1, 2, 2]
    assert state.next_calls == 3
    assert state.clears == 1


def test_unknown_recipe_does_not_discard_readable_stocks_or_block_later_pages():
    first = SimpleNamespace(stocks={1: 10, None: 0, 3: 30}, origin=(181, 114), has_next=True)
    main, state = make_recipe([first, page([3, 4, 5, 6], (181, 71))])

    assert main.scan_all_recipe_stocks() == {1: 10, 3: 30, 4: 40, 5: 50, 6: 60}
    assert state.scans == [0, 1, 1]
    assert state.next_calls == 2


def test_unreadable_titles_at_bottom_do_not_confirm_or_repeat_drags():
    main, state = make_recipe([page([1, 2, 3, 4], (181, 71))])
    main.recipe_ids = [None] * 4

    assert main.scan_all_recipe_stocks() == {}
    assert state.next_calls == state.clears == 0


def test_stock_scan_retries_failed_drags_instead_of_missing_later_recipes():
    first = page([1, 2, 3], has_next=True)
    main, state = make_recipe([first, first, first, page([3, 4, 5, 6], (181, 71))])

    assert main.scan_all_recipe_stocks() == {recipe_id: recipe_id * 10 for recipe_id in range(1, 7)}
    assert state.scans == [0, 1, 2, 3, 3]
    assert state.next_calls == 4


@pytest.mark.parametrize('delayed_screenshot', [False, True])
def test_stock_scan_continues_past_bottom_aligned_middle_pages(delayed_screenshot):
    pages = [page([1, 2, 3], has_next=True), page([3, 4, 5, 6], (181, 71)),
             page([5, 6, 7, 8], (181, 71))]
    main, state = make_recipe(pages)
    if delayed_screenshot:
        next_page = main.next_recipe_page
        loop = main.loop

        def next_page_with_old_frame():
            previous_image = main.device.image
            next_page()
            main.device.image = previous_image

        def loop_with_screenshots(**kwargs):
            for _ in loop(**kwargs):
                current = pages[state.index]
                main.device.image = (current.origin, tuple(current.stocks.items()))
                yield

        main.next_recipe_page = next_page_with_old_frame
        main.loop = loop_with_screenshots

    assert main.scan_all_recipe_stocks() == {recipe_id: recipe_id * 10 for recipe_id in range(1, 9)}
    assert state.scans == [0, 1, 2, 2]
    assert state.next_calls == 3
    assert state.clears == 1


@pytest.mark.parametrize('origin, count', [
    ((181, 114), 3),
    ((181, 162), 3),
    ((181, 69), 4),
    ((181, 73), 4),
    ((180, 71), 4),
    ((181, 71), 3),
])
def test_unchanged_unaligned_grid_does_not_end_the_scan(origin, count):
    current = page(range(1, count + 1), origin, has_next=True)
    main, state = make_recipe([current])

    assert main.scan_all_recipe_stocks() == current.stocks
    assert len(state.scans) == 4
    assert state.next_calls == 4
    assert state.clears == 0


@pytest.mark.parametrize('count', [1, 2, 3])
def test_short_top_list_does_not_need_another_drag(count):
    current = page(range(1, count + 1))
    main, state = make_recipe([current])

    assert main.scan_all_recipe_stocks() == current.stocks
    assert state.scans == [0]
    assert state.next_calls == 0
    assert state.clears == 1


@pytest.mark.parametrize('count', [1, 2, 3])
def test_short_top_grid_is_accepted_without_waiting(count):
    main, state = make_recipe([page(range(1, count + 1))])

    assert len(main.recipe_grid.buttons) == count
    assert state.grid_scans == [0]


@pytest.mark.parametrize('count', [1, 2])
def test_short_top_grid_waits_until_recipe_controls_load(count):
    main, state = make_recipe([page(range(1, count + 1))])
    loaded = iter([False, True])
    main.appear = lambda *args, **kwargs: next(loaded)

    assert len(main.recipe_grid.buttons) == count
    assert state.grid_scans == [0, 0]


@pytest.mark.parametrize('count', [1, 2])
def test_sparse_top_grid_with_another_title_keeps_retrying(count):
    current = page(range(1, count + 1), has_next=True)
    main, state = make_recipe([current])

    assert main.scan_all_recipe_stocks() == current.stocks
    assert len(state.scans) == 4
    assert state.clears == 0


@pytest.mark.parametrize('count', [1, 2, 3])
@pytest.mark.parametrize('method', ['next_recipe_page', 'prev_recipe_page'])
def test_short_list_page_navigation_does_not_drag(count, method):
    main, state = make_recipe([page(range(1, count + 1))])

    getattr(IslandRecipe, method)(main)

    assert state.drags == []
    assert state.screenshots == 0


def test_single_anchor_retains_its_detected_origin():
    main = object.__new__(IslandRecipe)
    main.device = SimpleNamespace(image=object())
    main._get_recipe_buttons = lambda: np.array([[0., 107.]])

    grid = main.get_recipe_grid()

    assert tuple(grid.origin) == (181, 162)
    assert tuple(grid.grid_shape) == (1, 1)
    main.recipe_grid = grid
    assert not main.recipe_at_bottom()


@pytest.mark.parametrize('top', [70, 71, 72])
def test_bottom_grid_is_confirmed_with_one_more_drag(top):
    current = page([1, 2, 3, 4], (181, top))
    settled = page([1, 2, 3, 4], (181, 71))
    settled.stocks[1] = 0
    main, state = make_recipe([current, settled])

    assert main.scan_all_recipe_stocks() == settled.stocks
    assert state.scans == [0, 1]
    assert state.next_calls == 1


def test_missing_interior_anchor_retains_the_last_recipe():
    main = object.__new__(IslandRecipe)
    main.device = SimpleNamespace(image=object())
    main._get_recipe_buttons = lambda: np.array([[0, 16], [0, 165], [0, 464]])
    main.recipe_grid = main.get_recipe_grid()

    assert tuple(main.recipe_grid.origin) == (181, 71)
    assert tuple(main.recipe_grid.grid_shape) == (1, 4)
    assert main.recipe_grid.buttons[-1].area == (181, 518, 461, 652)
    assert main.recipe_at_bottom()


def test_recipe_geometry_and_ids_share_the_current_frame():
    first, second = page([1, 2, 3]), page([2, 3, 4], (181, 110))
    main, _ = make_recipe([first])
    grid = main.recipe_grid

    assert main.recipe_ids == [1, 2, 3]
    assert main.recipe_grid is grid
    assert grid.buttons[0].area == (181, 114, 461, 248)

    main.device.image = (second.origin, tuple(second.stocks.items()))
    assert main.recipe_ids == [2, 3, 4]
    assert main.recipe_grid.buttons[0].area == (181, 110, 461, 244)


@pytest.mark.parametrize('method, control, dy', [
    ('next_recipe_page', 'ADB', -390), ('prev_recipe_page', 'MaaTouch', 440),
])
def test_recipe_drag_in_the_margin_returns_current_rows_after_release(method, control, dy):
    main, state = make_recipe([page([1, 2, 3], has_next=True)])
    main.device.config = SimpleNamespace(Emulator_ControlMethod=control)
    main.device.drag = lambda start, end, **kwargs: state.drags.append((start, end, kwargs))
    # A full row can pass while the first anchor barely moves.
    if dy > 0:
        released = [page([5, 6, 7], (181, 194)), page([4, 5, 6], (181, 202)), page([4, 5, 6], (181, 204))]
    else:
        released = [page([4, 5, 6], (181, 202)), page([5, 6, 7], (181, 194)), page([5, 6, 7], (181, 192))]

    def loop(skip_first=True, **kwargs):
        if skip_first:
            yield main.device.image
            return
        for row in released:
            main.device.image = row.origin, tuple(row.stocks.items())
            yield main.device.image

    main.loop = loop

    getattr(IslandRecipe, method)(main)

    assert len(state.drags) == 1
    start, end, options = state.drags[0]
    assert end[1] - start[1] == dy
    assert all(172 <= x <= 178 and 80 <= y <= 640 for x, y in (start, end))
    assert options['name'] == ('RECIPE_NEXT_PAGE_SWIPE' if dy < 0 else 'RECIPE_PREV_PAGE_SWIPE')
    assert main.recipe_ids == list(released[-1].stocks)
    assert tuple(main.recipe_grid.origin) == released[-1].origin


def test_empty_recipe_names_remain_unrecognized(monkeypatch):
    main = object.__new__(IslandRecipe)
    main.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
    main.recipe_grid = ButtonGrid(origin=(181, 114), delta=RECIPE_DELTA,
                                  button_shape=RECIPE_SIZE, grid_shape=(1, 3), name='RECIPE_GRID')
    monkeypatch.setattr(recipe_module.RECIPE_PRODUCT_NAME_OCR, 'ocr', lambda *args, **kwargs: ['', 'recipe', ''])
    monkeypatch.setattr(recipe_module, 'recipe_product_name_to_recipe_id', lambda *args, **kwargs: 17)

    assert main.recipe_ids == [None, 17, None]


@pytest.mark.parametrize('scanned', [(603006,), (901006, 603006), (901006,)])
def test_missing_recipe_stops_when_the_same_bottom_rows_repeat(scanned):
    main, state = make_recipe([page([901004, 901005, 901006, 901101], (181, 71)),
                               page([901006, 901101, 901102, 901103], (181, 71))])
    main.all_recipe_stocks = dict.fromkeys(scanned, 0)

    assert main.set_recipe(603006) is False
    assert state.next_calls == 2
    assert state.clears == 1


@pytest.mark.parametrize('scanned', [(603006,), (603006, 901001)])
def test_missing_recipe_in_short_list_does_not_drag(scanned):
    main, state = make_recipe([page([901001, 901002])])
    main.all_recipe_stocks = dict.fromkeys(scanned, 0)
    main.prev_recipe_page = lambda: pytest.fail('Scrolled a complete short list')

    assert main.set_recipe(603006) is False
    assert state.next_calls == 0


def test_unreadable_recipe_page_retries_without_dragging():
    main, state = make_recipe([page([1, 2, 3, 4], (181, 71))])
    main.all_recipe_stocks = {604001: 0}
    main.recipe_ids = [None] * 4

    assert main.set_recipe(604001) is False
    assert state.next_calls == 0


def test_recipe_before_current_page_can_move_back_from_bottom():
    main, state = make_recipe([page([1, 2, 3, 4], (181, 71))])
    main.all_recipe_stocks = {604001: 0, 1: 10, 2: 20, 3: 30, 4: 40}
    previous_calls = []
    main.prev_recipe_page = lambda: previous_calls.append(state.index)
    main.loop = lambda **kwargs: range(1)

    assert main.set_recipe(604001) is False
    assert previous_calls == [0]
    assert state.next_calls == 0


def test_recipe_selection_relocates_before_click_and_refreshes_after_snapping():
    main = object.__new__(IslandRecipe)
    picture = np.random.RandomState(1).randint(30, 180, (126, 272, 3)).astype(np.uint8)

    def frame(top, selected=False):
        image = np.full((720, 1280, 3), 50, dtype=np.uint8)
        image[top + 4:top + 130, 185:457] = picture
        if selected:
            image[top:top + 4, 181:461] = (57, 189, 255)
            image[top + 130:top + 134, 181:461] = (57, 189, 255)
            image[top:top + 134, 181:185] = (57, 189, 255)
            image[top:top + 134, 457:461] = (57, 189, 255)
        return image

    frames = [frame(413), frame(369), frame(369, selected=True)]
    state = SimpleNamespace(index=0, clicks=[], clears=0)
    main.device = SimpleNamespace(image=frames[0])
    main.all_recipe_stocks = {604007: 1, 604008: 1, 604101: 1, 604102: 1}

    def screenshot():
        state.index += 1
        main.device.image = frames[state.index]

    def loop(**kwargs):
        yield main.device.image
        while state.index < len(frames) - 1:
            screenshot()
            yield main.device.image

    def clear():
        state.clears += 1

    main.device.screenshot = screenshot
    main.device.click = lambda button: state.clicks.append((button.name, button.button))
    main.device.click_record_clear = clear
    main.loop = loop
    main.get_recipe_grid = lambda: ButtonGrid(
        origin=(181, 115 if state.index == 0 else 71), delta=RECIPE_DELTA,
        button_shape=RECIPE_SIZE, grid_shape=(1, 3 if state.index == 0 else 4), name='RECIPE_GRID')
    main.get_recipe_ids = lambda: [604007, 604008, 604101, 604102][:3 if state.index == 0 else 4]

    assert main.set_recipe(604101) is True
    assert len(state.clicks) == 1
    name, (left, top, right, bottom) = state.clicks[0]
    assert name == 'RECIPE_GRID_0_2'
    assert 181 < left < right < 461
    assert 369 < top < bottom < 503
    # Keep the tap centered in the left margin after the card snaps into place.
    assert top + bottom == 2 * 369 + RECIPE_SIZE[1]
    assert right < 181 + recipe_module.RECIPE_PRODUCT_IMAGE_AREA[0]
    # The closest corner must still leave room for the tap animation.
    anchor_x, anchor_y = recipe_module.RECIPE_ANCHOR_AREA[:2]
    assert (181 + anchor_x - right) ** 2 + (369 + anchor_y - bottom) ** 2 >= 50 ** 2
    assert main.recipe_grid.origin[1] == 71
    assert main.recipe_ids == [604007, 604008, 604101, 604102]
    assert state.clears == 1
