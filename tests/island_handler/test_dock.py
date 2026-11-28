"""Screenshot golden results; awaiting human review of collection/ images."""
from types import SimpleNamespace

import numpy as np
import pytest

import module.island_handler.dock_scanner as scanner_module
from module.base.button import Button, ButtonGrid
from module.testing.screenshot import image

from module.island_handler.dock import IslandDock, dock_character_matches
from module.island_handler.dock_scanner import (
    ISLAND_DOCK_CARD_GRIDS, EmotionScanner, GradeScanner, IdentityScanner, IslandEmotionCounterOcr,
)


class TestDockSelection:
    @staticmethod
    def frame(top, selected=False, seed=1):
        frame = np.full((720, 1280, 3), 30, dtype=np.uint8)
        card = np.random.RandomState(seed).randint(40, 160, (164, 124, 3)).astype(np.uint8)
        border = (19, 181, 231) if selected else (60, 60, 60)
        card[:4] = card[-4:] = border
        card[:, :4] = card[:, -4:] = border
        frame[top:top + 164, 196:320] = card
        return frame

    @staticmethod
    def main(frames):
        main = object.__new__(IslandDock)
        main.device = SimpleNamespace(image=frames[0])
        main.appear = lambda *args, **kwargs: True
        main.frame_index = 0
        clicks = []
        checks = []

        def loop(skip_first=True, timeout=None):
            if skip_first:
                yield main.device.image
            for index, frame in enumerate(frames[1:], 1):
                main.frame_index = index
                main.device.image = frame
                yield frame

        def click(button):
            clicks.append((button.name, button.button))

        def is_selected(button, **kwargs):
            checks.append((main.frame_index, button.area))
            return IslandDock.is_button_selected(main, button, **kwargs)

        main.loop = loop
        main.device.click = click
        main.is_button_selected = is_selected
        return main, clicks, checks

    def test_selects_moving_card_and_confirms_at_its_new_position(self):
        main, clicks, checks = self.main([
            self.frame(280), self.frame(268), self.frame(256, selected=True),
        ])
        button = Button(area=(196, 280, 320, 444), color=(),
                        button=(196, 280, 320, 444), name='CARD_1_0')

        assert main.island_dock_select_one(button) is True

        assert len(clicks) == 1
        name, area = clicks[0]
        left, top, right, bottom = area
        assert name == 'CARD_1_0'
        assert 196 < left < right < 320
        assert 268 < top < bottom < 432
        assert checks[-1] == (2, (196, 256, 320, 420))

    def test_rejects_another_selected_character_in_the_same_position(self):
        main, clicks, _ = self.main([
            self.frame(280), self.frame(280, selected=True, seed=2),
        ])
        button = Button(area=(196, 280, 320, 444), color=(),
                        button=(196, 280, 320, 444), name='CARD_1_0')

        assert main.island_dock_select_one(button) is False
        assert clicks == []


@pytest.fixture(autouse=True)
def settled_screenshot(monkeypatch):
    # Each collection image supplies one settled frame. Motion is tested with frame sequences.
    monkeypatch.setattr(IslandDock, '_stable_dock_frames', lambda self, skip_first=True: iter([self.dock_grid]))


@pytest.mark.parametrize('text, expected', [
    ('13/15', (0, 0, 0)),
    ('15/15', (0, 0, 0)),
    ('0/150', (0, 150, 150)),
    ('999/999', (999, 0, 999)),
])
def test_emotion_counter_rejects_clipped_capacity_and_preserves_valid_values(text, expected):
    assert IslandEmotionCounterOcr([]).after_process(text) == expected


def test_current_emotion_distinguishes_missing_counter_from_zero(monkeypatch):
    scanner = EmotionScanner(ISLAND_DOCK_CARD_GRIDS)
    monkeypatch.setattr(scanner.ocr_model, 'ocr', lambda image: [(0, 0, 0), (0, 150, 150)])
    assert scanner.scan(None) == [None, 0]


@pytest.mark.parametrize('scores, expected', [
    ([('B', 0.96), ('D', 0.99)], 'D'),
    ([('A', 0.604), ('E', 0.9315)], 'E'),
    ([('A', 0.604), ('E', 0.70)], 'unknown'),
    ([('A', 0.), ('E', 0.)], 'unknown'),
], ids=['best_match', 'subpixel_e', 'poor_match', 'blank'])
def test_grade_scanner_chooses_the_highest_matching_score(scores, expected):
    class ScoredTemplate:
        def __init__(self, score):
            self.score = score

        def match_result(self, image):
            return self.score, None

    scanner = GradeScanner(ISLAND_DOCK_CARD_GRIDS)
    scanner.templates = {ScoredTemplate(score): grade for grade, score in scores}

    assert scanner._match(object()) == expected


def test_local_portraits_distinguish_similar_characters_and_an_empty_placeholder():
    scanner = IdentityScanner(ISLAND_DOCK_CARD_GRIDS)
    portrait = np.zeros((54, 68, 3), dtype=np.uint8)
    for identity in ('Takao', 'Atago', 'Yat_Sen', 'Royal_Fortune', 'Workerjuu', 'Laffey'):
        portrait[2:52, 2:66] = scanner.templates[identity]
        assert scanner._match(portrait) == identity
    assert scanner._match(np.zeros_like(portrait)) == 'unknown'


def test_identity_cache_reuses_exact_crops_after_motion_and_rechecks_changed_portraits(monkeypatch):
    grid = ButtonGrid(origin=(56, 139), delta=(140, 180), button_shape=(124, 164), grid_shape=(2, 1))
    scanner = IdentityScanner(grid)
    unknown = np.random.RandomState(1).randint(0, 255, (50, 64, 3)).astype(np.uint8)
    matches = []
    match = scanner._match

    def counted(portrait):
        matches.append(portrait.copy())
        return match(portrait)

    def frame(portraits):
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        for button, portrait in zip(scanner.grids.buttons, portraits):
            x, y = button.area[:2]
            image[y + 17:y + 67, x + 30:x + 94] = portrait
        return image

    monkeypatch.setattr(scanner, '_match', counted)
    first = frame([scanner.templates['Workerjuu'], unknown])
    assert scanner.scan(first) == ['Workerjuu', 'unknown']
    assert len(matches) == 2
    first[:] = 255
    scanner.grids = grid.move((0, 3))
    assert scanner.scan(frame([unknown, scanner.templates['Workerjuu']])) == ['unknown', 'Workerjuu']
    assert len(matches) == 2
    assert scanner.scan(frame([unknown, scanner.templates['Laffey']])) == ['unknown', 'Laffey']
    assert len(matches) == 3


class TestDockGrid:
    @image('island/dock/a4f3aae4', server='cn')
    def test_full_bottom_rows(self, main: IslandDock):
        grid = main.dock_grid
        actual = dict(origin=tuple(grid.origin), shape=tuple(grid.grid_shape),
                      bottom=main.island_dock_at_bottom(), third_row=main.island_dock_has_third_row())
        main.device.review(actual, [(button.area, button.name) for button in grid.buttons])
        assert actual == dict(origin=(56, 206), shape=(6, 2), bottom=True, third_row=False)

    @image('island/dock/7fa4c81a', server='jp')
    def test_bottom_with_partial_last_row(self, main: IslandDock):
        grid = main.dock_grid
        actual = dict(origin=tuple(grid.origin), shape=tuple(grid.grid_shape),
                      bottom=main.island_dock_at_bottom(), third_row=main.island_dock_has_third_row())
        main.device.review(actual, [(button.area, button.name) for button in grid.buttons])
        assert actual == dict(origin=(56, 206), shape=(6, 2), bottom=True, third_row=False)

    @image('island/dock/65c571e2', server='en')
    def test_bottom_with_only_a_green_anchor_on_the_last_row(self, main: IslandDock):
        grid = main.dock_grid
        actual = dict(origin=tuple(grid.origin), shape=tuple(grid.grid_shape),
                      bottom=main.island_dock_at_bottom(), third_row=main.island_dock_has_third_row())
        main.device.review(actual, [(button.area, button.name) for button in grid.buttons])
        assert actual == dict(origin=(56, 206), shape=(6, 2), bottom=True, third_row=False)

    @image('island/dock/f9bd49a5', server='jp')
    def test_top_has_a_clipped_third_row(self, main: IslandDock):
        grid = main.dock_grid
        actual = dict(origin=tuple(grid.origin), shape=tuple(grid.grid_shape),
                      bottom=main.island_dock_at_bottom(), third_row=main.island_dock_has_third_row())
        main.device.review(actual, [(button.area, button.name) for button in grid.buttons])
        assert actual == dict(origin=(56, 139), shape=(6, 2), bottom=False, third_row=True)


class TestCharactersEN:
    @image('island/dock/65c571e2', server='en')
    def test_selected_character_on_a_partial_bottom_row(self, main: IslandDock, monkeypatch):
        ocr = IslandEmotionCounterOcr.ocr
        ocr_images = []

        def counted_ocr(scanner, screenshot, *args, **kwargs):
            ocr_images.append(screenshot)
            return ocr(scanner, screenshot, *args, **kwargs)

        monkeypatch.setattr(IslandEmotionCounterOcr, 'ocr', counted_ocr)
        matches = []
        folders = []
        match, load_folder = IdentityScanner._match, scanner_module.load_folder

        def counted_match(scanner, portrait):
            matches.append(portrait)
            return match(scanner, portrait)

        def counted_folder(folder, *args, **kwargs):
            folders.append(folder)
            return load_folder(folder, *args, **kwargs)

        monkeypatch.setattr(IdentityScanner, '_match', counted_match)
        monkeypatch.setattr(scanner_module, 'load_folder', counted_folder)
        characters = main.island_dock_scan_page()
        actual = [dict(identity=character.identity, emotion=character.emotion,
                       emotion_limit=character.emotion_limit, grade=character.grade,
                       status=character.status,
                       selected=main.is_button_selected(character.button, color=(19, 181, 231)))
                  for character in characters]
        regions = [(character.button.area, str(entry)) for character, entry in zip(characters, actual)]
        main.device.review(actual, regions)
        assert actual == [
            dict(identity='Belfast', emotion=120, emotion_limit=120, grade='C', status='occupied', selected=False),
            dict(identity='Shimakaze', emotion=150, emotion_limit=150, grade='C', status='occupied', selected=False),
            dict(identity='Le_Malin', emotion=150, emotion_limit=150, grade='C', status='free', selected=False),
            dict(identity='New_Jersey', emotion=150, emotion_limit=150, grade='B', status='occupied', selected=False),
            dict(identity='Akashi', emotion=120, emotion_limit=120, grade='B', status='occupied', selected=False),
            dict(identity='Ying_Swei', emotion=150, emotion_limit=150, grade='B', status='free', selected=False),
            dict(identity='Saratoga', emotion=150, emotion_limit=150, grade='B', status='free', selected=True),
        ]
        assert len(ocr_images) == 1
        assert ocr_images[0] is main.device.image
        page = main.dock_page
        assert len(matches) == 7
        assert page.portraits == (None,) * 7
        highlighted = main.device.image.copy()
        for character in characters:
            x, y, right, bottom = character.button.area
            highlighted[y:y + 4, x:right] = (19, 181, 231)
            highlighted[bottom - 4:bottom, x:right] = (19, 181, 231)
        main.device.image = highlighted
        assert main.dock_page.same_cards(page)
        assert len(matches) == 7
        assert len(folders) == 1


@pytest.mark.parametrize('disabled', [('identity', 'grade'), ('identity', 'emotion_limit', 'grade')])
class TestShortDocksTW:
    @staticmethod
    def check_short_search(main, monkeypatch, disabled):
        monkeypatch.setattr(main, 'island_dock_sort_method_dsc_set', lambda **kwargs: None)

        def next_page(**kwargs):
            pytest.fail('Swiped past a short dock with an empty final slot')

        monkeypatch.setattr(main, 'next_dock_page', next_page)
        pages = []
        result, completed = main.island_dock_search(lambda page: pages.append(page), disabled=disabled)
        grid = main.dock_grid
        actual = dict(origin=tuple(grid.origin), shape=tuple(grid.grid_shape),
                      third_row=main.island_dock_has_third_row(),
                      scanned_slots=[len(page) for page in pages], completed=completed)
        main.device.review(actual, [(button.area, button.name) for button in grid.buttons])
        assert actual == dict(origin=(56, 139), shape=(6, 2), third_row=False,
                              scanned_slots=[11], completed=True)
        assert result is None
        assert main.device.drags == []

    @image('island/dock/9079daa2', server='tw')
    def test_short_descending_list_stops_without_swiping(self, main: IslandDock, monkeypatch, disabled):
        self.check_short_search(main, monkeypatch, disabled)

    @image('island/dock/8e690ac0', server='tw')
    def test_short_ascending_list_stops_without_swiping(self, main: IslandDock, monkeypatch, disabled):
        self.check_short_search(main, monkeypatch, disabled)


class TestCharactersJP:
    @image('island/dock/68676026', server='jp')
    def test_stamina_across_short_fill_and_text_boundaries(self, main: IslandDock):
        expected = {
            'Hwah_Jah': (0, 150),
            'Leonardo_da_Vinci': (16, 150),
            'Mogador': (64, 150),
            'Le_Malin': (80, 150),
            'Chang_Feng': (51, 130),
            'Akashi': (76, 120),
        }
        characters = main.island_dock_scan_page()
        actual = {c.identity: (c.emotion, c.emotion_limit) for c in characters if c.identity in expected}
        main.device.review(actual, [(c.button.area, str(actual[c.identity]))
                                    for c in characters if c.identity in expected])
        assert actual == expected

    @image('island/dock/f9bd49a5', server='jp')
    def test_two_selected_characters(self, main: IslandDock):
        characters = main.island_dock_scan_page()
        actual = dict(in_dock=main.is_in_island_dock(), characters=[dict(
            identity=character.identity, emotion=character.emotion, emotion_limit=character.emotion_limit,
            grade=character.grade, status=character.status, area=character.button.area,
            button=character.button.button,
            selected=main.is_button_selected(character.button, color=(19, 181, 231)))
            for character in characters])
        regions = [(entry['area'], 'character #{} {} emotion={}/{} grade={} status={} selected={}'.format(
            index, entry['identity'], entry['emotion'], entry['emotion_limit'], entry['grade'],
            entry['status'], entry['selected'])) for index, entry in enumerate(actual['characters'])]
        main.device.review(actual, regions)
        assert actual == {
            'characters': [
                {
                    'area': (56, 139, 180, 303),
                    'button': (56, 139, 180, 303),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'A',
                    'identity': 'Le_Malin',
                    'selected': False,
                    'status': 'occupied',
                },
                {
                    'area': (196, 139, 320, 303),
                    'button': (196, 139, 320, 303),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'B',
                    'identity': 'Chao_Ho',
                    'selected': False,
                    'status': 'occupied',
                },
                {
                    'area': (336, 139, 460, 303),
                    'button': (336, 139, 460, 303),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'B',
                    'identity': 'August_von_Parseval',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (476, 139, 600, 303),
                    'button': (476, 139, 600, 303),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'A',
                    'identity': 'Prinz_Eugen',
                    'selected': False,
                    'status': 'occupied',
                },
                {
                    'area': (616, 139, 740, 303),
                    'button': (616, 139, 740, 303),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'A',
                    'identity': 'Shimakaze',
                    'selected': True,
                    'status': 'free',
                },
                {
                    'area': (756, 139, 880, 303),
                    'button': (756, 139, 880, 303),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'B',
                    'identity': 'Cheshire',
                    'selected': True,
                    'status': 'free',
                },
                {
                    'area': (56, 319, 180, 483),
                    'button': (56, 319, 180, 483),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'A',
                    'identity': 'Unicorn',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (196, 319, 320, 483),
                    'button': (196, 319, 320, 483),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'A',
                    'identity': 'Hood',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (336, 319, 460, 483),
                    'button': (336, 319, 460, 483),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'B',
                    'identity': 'Helena',
                    'selected': False,
                    'status': 'occupied',
                },
                {
                    'area': (476, 319, 600, 483),
                    'button': (476, 319, 600, 483),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'C',
                    'identity': 'Ying_Swei',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (616, 319, 740, 483),
                    'button': (616, 319, 740, 483),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'C',
                    'identity': 'Amagi_chan',
                    'selected': False,
                    'status': 'occupied',
                },
                {
                    'area': (756, 319, 880, 483),
                    'button': (756, 319, 880, 483),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'C',
                    'identity': 'New_Jersey',
                    'selected': False,
                    'status': 'occupied',
                },
            ],
            'in_dock': True,
        }

    @image('island/dock/5c2752bc', server='jp')
    def test_one_selected_character(self, main: IslandDock):
        characters = main.island_dock_scan_page()
        actual = dict(in_dock=main.is_in_island_dock(), characters=[dict(
            identity=character.identity, emotion=character.emotion, emotion_limit=character.emotion_limit,
            grade=character.grade, status=character.status, area=character.button.area,
            button=character.button.button,
            selected=main.is_button_selected(character.button, color=(19, 181, 231)))
            for character in characters])
        regions = [(entry['area'], 'character #{} {} emotion={}/{} grade={} status={} selected={}'.format(
            index, entry['identity'], entry['emotion'], entry['emotion_limit'], entry['grade'],
            entry['status'], entry['selected'])) for index, entry in enumerate(actual['characters'])]
        main.device.review(actual, regions)
        assert actual == {
            'characters': [
                {
                    'area': (56, 139, 180, 303),
                    'button': (56, 139, 180, 303),
                    'emotion': 999,
                    'emotion_limit': 999,
                    'grade': 'E',
                    'identity': 'Workerjuu',
                    'selected': True,
                    'status': 'free',
                },
                {
                    'area': (196, 139, 320, 303),
                    'button': (196, 139, 320, 303),
                    'emotion': 0,
                    'emotion_limit': 110,
                    'grade': 'E',
                    'identity': 'Anchorage',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (336, 139, 460, 303),
                    'button': (336, 139, 460, 303),
                    'emotion': 110,
                    'emotion_limit': 110,
                    'grade': 'E',
                    'identity': 'Fei_Yuen',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (476, 139, 600, 303),
                    'button': (476, 139, 600, 303),
                    'emotion': 110,
                    'emotion_limit': 110,
                    'grade': 'E',
                    'identity': 'Leonardo_da_Vinci',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (616, 139, 740, 303),
                    'button': (616, 139, 740, 303),
                    'emotion': 2,
                    'emotion_limit': 110,
                    'grade': 'E',
                    'identity': 'Mogador',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (756, 139, 880, 303),
                    'button': (756, 139, 880, 303),
                    'emotion': 110,
                    'emotion_limit': 110,
                    'grade': 'E',
                    'identity': 'Royal_Fortune',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (56, 319, 180, 483),
                    'button': (56, 319, 180, 483),
                    'emotion': 110,
                    'emotion_limit': 110,
                    'grade': 'E',
                    'identity': 'Oceana',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (196, 319, 320, 483),
                    'button': (196, 319, 320, 483),
                    'emotion': 110,
                    'emotion_limit': 110,
                    'grade': 'D',
                    'identity': 'William_D_Porter',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (336, 319, 460, 483),
                    'button': (336, 319, 460, 483),
                    'emotion': 130,
                    'emotion_limit': 130,
                    'grade': 'D',
                    'identity': 'Saratoga',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (476, 319, 600, 483),
                    'button': (476, 319, 600, 483),
                    'emotion': 110,
                    'emotion_limit': 110,
                    'grade': 'D',
                    'identity': 'Javelin',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (616, 319, 740, 483),
                    'button': (616, 319, 740, 483),
                    'emotion': 110,
                    'emotion_limit': 110,
                    'grade': 'D',
                    'identity': 'Takao',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (756, 319, 880, 483),
                    'button': (756, 319, 880, 483),
                    'emotion': 110,
                    'emotion_limit': 110,
                    'grade': 'D',
                    'identity': 'Atago',
                    'selected': False,
                    'status': 'free',
                },
            ],
            'in_dock': True,
        }


class TestEmotionOnlyJP:
    @image('island/dock/5c2752bc', server='jp')
    def test_without_identity_or_grade_recognition(self, main: IslandDock):
        characters = main.island_dock_scan_page(disabled=('identity', 'emotion_limit', 'grade'))
        assert len(characters) == 12
        assert all(c.identity is None and c.emotion_limit is None and c.grade is None for c in characters)
        candidates = [c for c in characters if dock_character_matches(c, emotion=(80, 150))]
        areas = [c.button.area for c in candidates]
        main.device.review(dict(areas=areas), [(c.button.area, f'emotion={c.emotion}') for c in candidates])
        assert areas == [
            (336, 139, 460, 303), (476, 139, 600, 303), (756, 139, 880, 303),
            (56, 319, 180, 483), (196, 319, 320, 483), (336, 319, 460, 483),
            (476, 319, 600, 483), (616, 319, 740, 483), (756, 319, 880, 483),
        ]


class TestCharactersCN:
    @image('island/dock/a4f3aae4', server='cn')
    def test_no_selected_characters(self, main: IslandDock):
        characters = main.island_dock_scan_page()
        actual = dict(in_dock=main.is_in_island_dock(), characters=[dict(
            identity=character.identity, emotion=character.emotion, emotion_limit=character.emotion_limit,
            grade=character.grade, status=character.status, area=character.button.area,
            button=character.button.button,
            selected=main.is_button_selected(character.button, color=(19, 181, 231)))
            for character in characters])
        regions = [(entry['area'], 'character #{} {} emotion={}/{} grade={} status={} selected={}'.format(
            index, entry['identity'], entry['emotion'], entry['emotion_limit'], entry['grade'],
            entry['status'], entry['selected'])) for index, entry in enumerate(actual['characters'])]
        main.device.review(actual, regions)
        assert actual == {
            'characters': [
                {
                    'area': (56, 206, 180, 370),
                    'button': (56, 206, 180, 370),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'C',
                    'identity': 'William_D_Porter',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (196, 206, 320, 370),
                    'button': (196, 206, 320, 370),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'A',
                    'identity': 'Yat_Sen',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (336, 206, 460, 370),
                    'button': (336, 206, 460, 370),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'A',
                    'identity': 'Prinz_Eugen',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (476, 206, 600, 370),
                    'button': (476, 206, 600, 370),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'A',
                    'identity': 'Javelin',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (616, 206, 740, 370),
                    'button': (616, 206, 740, 370),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'C',
                    'identity': 'Explorer',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (756, 206, 880, 370),
                    'button': (756, 206, 880, 370),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'C',
                    'identity': 'Navigator',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (56, 386, 180, 550),
                    'button': (56, 386, 180, 550),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'B',
                    'identity': 'Oceana',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (196, 386, 320, 550),
                    'button': (196, 386, 320, 550),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'B',
                    'identity': 'Fei_Yuen',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (336, 386, 460, 550),
                    'button': (336, 386, 460, 550),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'C',
                    'identity': 'Takao',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (476, 386, 600, 550),
                    'button': (476, 386, 600, 550),
                    'emotion': 150,
                    'emotion_limit': 150,
                    'grade': 'A',
                    'identity': 'Hood',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (616, 386, 740, 550),
                    'button': (616, 386, 740, 550),
                    'emotion': 110,
                    'emotion_limit': 150,
                    'grade': 'C',
                    'identity': 'Laffey',
                    'selected': False,
                    'status': 'free',
                },
                {
                    'area': (756, 386, 880, 550),
                    'button': (756, 386, 880, 550),
                    'emotion': 999,
                    'emotion_limit': 999,
                    'grade': 'E',
                    'identity': 'Workerjuu',
                    'selected': False,
                    'status': 'free',
                },
            ],
            'in_dock': True,
        }
