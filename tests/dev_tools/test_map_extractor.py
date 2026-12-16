from unittest import TestCase
from unittest.mock import patch

from dev_tools import map_extractor
from dev_tools.slpp import slpp


def chapter(*ids, refresh=1):
    return dict(
        id=123, chapter_name='T2', name='test', profiles='', boss_refresh=6,
        enemy_refresh={0: 1}, elite_refresh={}, box_refresh={},
        ai_expedition_list=dict(enumerate(ids)), ai_refresh={0: refresh},
        grids={i: [i // 9, i % 9, True, int(i == 0)] for i in range(54)},
        land_based={}, story_refresh_boss='', is_limit_move=1, is_ambush=0,
        is_air_attack=0, star_require_1=1, star_require_2=2, star_require_3=3,
    )


class TestSwipeGeometry(TestCase):
    def test_drag_depends_on_y_offset_only(self):
        theme = ['sea', 45, 20, -250, -50, 100, 100, 4, 4]
        baseline = map_extractor.tile_drag_pixels(theme)
        theme[3] -= 200
        self.assertEqual(map_extractor.tile_drag_pixels(theme), baseline)
        theme[4] -= 200
        x, y = map_extractor.tile_drag_pixels(theme)
        self.assertGreater(x, baseline[0])
        self.assertGreater(y, baseline[1])

    def test_distance_survives_invalid_legacy_projection(self):
        theme = ['sea', 75, 20, 0, 0, 100, 100, 4, 4]
        distance, = map_extractor.swipe_config(theme)
        self.assertTrue(distance.startswith('    MAP_SWIPE_DISTANCE = ('))

    def test_effective_tile_drag(self):
        import math

        theme = ['sea', 45, 20, -250, -50, 100, 100, 4, 4]
        x, y = map_extractor.tile_drag_pixels(theme)
        self.assertAlmostEqual(x, 131.64469, places=4)
        self.assertAlmostEqual(y, 93.08686, places=4)
        theme[1] = 40
        theme[6] = 110
        x, y = map_extractor.tile_drag_pixels(theme)
        self.assertAlmostEqual(y / x, 114 / 104 * math.cos(math.radians(40)))
        sx, sy = map_extractor.tile_drag_pixels(theme, (1920, 1080))
        self.assertAlmostEqual(sx, 1.5 * x)
        self.assertAlmostEqual(sy, 1.5 * y)


class TestStageUI(TestCase):
    def test_chapter_switch_layouts(self):
        for tabs, suffix in [
            (('part1', 'part2', 'sp', 'ex'), ''),
            (('normal', 'advanced', 'sp', 'ex'), ''),
            (('normal', 'material', 'sp', 'ex'), ''),
            (('normal', 'sp'), '_SP'),
            (('normal', 'sp', 'ex'), '_SPEX'),
        ]:
            with self.subTest(tabs=tabs):
                maps = {i: dict(ui_type=10, on_activity=7, type=8 if tab in ('sp', 'ex') else 4,
                                map_name='levelscene_mapselect_' + tab)
                        for i, tab in enumerate(tabs)}
                maps[10] = dict(maps[0], type=5)
                maps[11] = dict(maps[0], on_activity=8)
                with patch.object(map_extractor, 'EXPEDITION_DATA_BY_MAP', maps):
                    for index in (0, 10, tabs.index('sp')):
                        config = map_extractor.stage_ui_config(dict(id=123), maps[index])
                        switches = [k for k in config if k.startswith('MAP_CHAPTER_SWITCH_')]
                        self.assertEqual(switches, ['MAP_CHAPTER_SWITCH_20241219' + suffix])

    def test_skip_unrecognized_sidebar(self):
        for activity, ui_type, tabs in [(0, 10, ('normal', 'sp')), (7, 9, ('normal', 'sp')),
                                        (7, 10, ('sp', 'normal')), (7, 10, ('normal', 'sp', 'other'))]:
            maps = {i: dict(ui_type=ui_type, on_activity=activity, type=4, map_name='levelscene_mapselect_' + tab)
                    for i, tab in enumerate(tabs)}
            self.assertIsNone(map_extractor.chapter_switch_config(maps[0], maps))

    def test_group_selects_difficulty_for_both_members(self):
        groups = slpp.decode('{{101, 121}, {141}}')
        for ui_type in (9, 10, 13, 14, 15):
            data = dict(ui_type=ui_type, chapterGroups=groups)
            for chapter_id in (101, 121, 141):
                with self.subTest(ui_type=ui_type, chapter_id=chapter_id):
                    config = map_extractor.stage_ui_config(dict(id=chapter_id), data)
                    self.assertEqual(config['STAGE_ENTRANCE'], ['half', '20240725'])
                    self.assertEqual(config['MAP_HAS_MODE_SWITCH'], chapter_id != 141)

    def test_unknown_layout_or_missing_group(self):
        groups = slpp.decode('{{101, 121}}')
        for ui_type in (1, 99, None):
            data = dict(ui_type=ui_type, chapterGroups=groups)
            self.assertEqual(map_extractor.stage_ui_config(dict(id=101), data), {})
        for groups in (groups, {}, ''):
            data = dict(ui_type=10, chapterGroups=groups)
            self.assertNotIn('MAP_HAS_MODE_SWITCH', map_extractor.stage_ui_config(dict(id=141), data))

    def test_inherited_config_overrides_difficulty(self):
        data = dict(chapter(1, refresh=0), map=900)
        maps = {900: dict(ui_type=10, chapterGroups=slpp.decode('{{111, 112}, {123}}'))}
        with patch.multiple(map_extractor, create=True, MAP_EVENT_LIST={}, EXPEDITION_DATA_BY_MAP=maps):
            source = '\n'.join(map_extractor.MapData(data, None).get_file_lines(False))
        self.assertIn('class Config(ConfigBase):', source)
        self.assertIn("STAGE_ENTRANCE = ['half', '20240725']", source)
        self.assertIn('MAP_HAS_MODE_SWITCH = False', source)


class TestStageLimit(TestCase):
    def test_generated_one_time_stage(self):
        for count, hide, progress, expected in [
            (1, 0, 100, True),
            (0, 1, 100, True),
            (0, 1, 50, False),
            (0, 0, 100, False),
            (2, 0, 100, False),
        ]:
            with self.subTest(count=count, hide=hide, progress=progress):
                data = dict(chapter(1, refresh=0), count=count, progress_boss=progress)
                settings = {data['id']: dict(hide=hide)} if hide else {}
                with patch.multiple(map_extractor, create=True, MAP_EVENT_LIST={}, CHAPTER_SETTING=settings):
                    lines = map_extractor.MapData(data, None).get_file_lines(False)
                self.assertIn(f'    MAP_IS_ONE_TIME_STAGE = {expected}', lines)
                self.assertFalse(any('STAGE_INCREASE_AB' in line for line in lines))


class TestSirenConfig(TestCase):
    def generate(self, data, loop=None):
        expeditions = {
            2: dict(type=95, icon_type=1, icon='zl1', ai_mov=2),
            3: dict(type=98, icon_type=2, icon='sairenhangmu_i', ai_mov=3),
            5: dict(type=95, icon_type=1, icon='zl1', ai_mov=0),
            4: dict(type=95, icon_type=2, icon='fengfan_lingti_boss02', ai_mov=2),
        }
        with patch.multiple(map_extractor, create=True, MAP_EVENT_LIST={}, EXPECTATION_DATA=expeditions):
            stage = map_extractor.MapData(data, loop)
        source = '\n'.join(stage.get_file_lines(False))
        compile(source, 't2.py', 'exec')
        return source

    def test_swipe_uses_local_theme_even_for_inherited_config(self):
        data = chapter(2)
        data['theme'] = slpp.decode('{"sea",45,20,-296,-360,100,100,4,4,""}')
        source = self.generate(data)
        self.assertIn('class Config(ConfigBase):', source)
        self.assertIn('MAP_SWIPE_DISTANCE = (152.350, 107.727)', source)
        self.assertIn('MAP_SWIPE_MULTIPLY = (1.250, 1.277)', source)
        self.assertIn('MAP_SWIPE_MULTIPLY_MINITOUCH = (1.209, 1.235)', source)
        self.assertIn('MAP_SWIPE_MULTIPLY_MAATOUCH = (1.174, 1.198)', source)
        data['theme'][4] = -147
        source = self.generate(data)
        self.assertIn('MAP_SWIPE_DISTANCE = (137.492, 97.221)', source)
        self.assertIn('MAP_SWIPE_MULTIPLY_MINITOUCH = (1.091, 1.114)', source)

    def test_missing_or_invalid_theme(self):
        data = chapter(2)
        self.assertIn('MAP_SWIPE_DISTANCE = None', self.generate(data))
        for theme in ({}, {1: 45}, ['sea', 45, 0, 0, 0, 100, 100, 4, 4]):
            data['theme'] = theme
            self.assertIn('MAP_SWIPE_DISTANCE = None', self.generate(data))

    def test_preinstalled_sirens_without_ai_refresh(self):
        data = chapter(1, refresh=0)
        for grid in data['grids'].values():
            grid[0] += 3
            grid[1] += 4
        events = {123: dict(event_list={0: 936}, event_list_loop={0: 936})}
        effect = slpp.decode('{"enemy", {{2084301, {4, 6}}, {101, {4, 7}}}}')
        template = {936: dict(preinstall=3, effect={0: effect})}
        expeditions = {2084301: dict(type=98, icon_type=2, icon='kaiersheng_alter', ai_mov=2),
                       101: dict(type=1, icon_type=1)}
        with patch.multiple(map_extractor, create=True, MAP_EVENT_LIST=events,
                            MAP_EVENT_TEMPLATE=template, EXPECTATION_DATA=expeditions):
            stage = map_extractor.MapData(data, data)
        self.assertEqual(stage.spawn_data[0], dict(battle=0, enemy=2, siren=1))
        self.assertIsNone(stage.spawn_data_loop)
        self.assertEqual(stage.map_data[2, 1], 'MS')
        self.assertEqual(stage.map_data[3, 1], 'ME')
        self.assertTrue(stage.MAP_HAS_SIREN)
        self.assertFalse(stage.MAP_HAS_MOVABLE_ENEMY)
        source = '\n'.join(stage.get_file_lines(False))
        compile(source, 't2.py', 'exec')
        self.assertIn('C2.is_siren = True  # kaiersheng_alter', source)
        self.assertIn("MAP_SIREN_TEMPLATE = ['kaiersheng_alter']", source)
        self.assertEqual(source.count('self.clear_siren()'), 2)

    def test_preinstalled_siren_in_clear_mode_only(self):
        data = chapter(1, refresh=0)
        events = {123: dict(event_list={}, event_list_loop={0: 936})}
        template = {936: dict(preinstall=3, effect={0: slpp.decode('{"enemy", {{3, {1, 2}}}}')})}
        with patch.multiple(map_extractor, create=True, MAP_EVENT_LIST=events,
                            MAP_EVENT_TEMPLATE=template, EXPECTATION_DATA={3: dict(type=98, icon='elite')}):
            stage = map_extractor.MapData(data, data)
        self.assertEqual(stage.MAP_SIREN_TEMPLATE, ['elite'])
        self.assertNotIn('siren', stage.spawn_data[0])
        self.assertEqual(stage.spawn_data_loop[0]['siren'], 1)
        self.assertIn('C2.is_siren = self.map_is_clear_mode  # elite', '\n'.join(stage.get_file_lines(False)))

    def test_marker_only(self):
        source = self.generate(chapter(2))
        self.assertIn('MAP_SIREN_TEMPLATE = []', source)
        self.assertIn('MAP_SIREN_HAS_BOSS_ICON_SMALL = True', source)
        self.assertIn('MAP_HAS_SIREN = True', source)
        self.assertIn('MOVABLE_ENEMY_TURN = (2,)', source)
        self.assertEqual(source.count('self.clear_siren()'), 2)

    def test_stationary_siren(self):
        source = self.generate(chapter(5))
        self.assertIn('MAP_HAS_SIREN = True', source)
        self.assertIn('MAP_HAS_MOVABLE_ENEMY = False', source)
        self.assertNotIn('MOVABLE_ENEMY_TURN = (0,)', source)

    def test_spine_models(self):
        source = self.generate(chapter(3, 4))
        self.assertIn("MAP_SIREN_TEMPLATE = ['CV', 'TempestaGhostBoss02']", source)
        self.assertIn('MAP_SIREN_HAS_BOSS_ICON_SMALL = False', source)

    def test_only_unmarked_type_95_needs_a_template(self):
        source = self.generate(chapter(2, 4))
        self.assertIn("MAP_SIREN_TEMPLATE = ['TempestaGhostBoss02']", source)
        self.assertIn('MAP_SIREN_HAS_BOSS_ICON_SMALL = True', source)

    def test_mixed_clear_mode(self):
        source = self.generate(chapter(2), chapter(2, 3, 3))
        self.assertIn("MAP_SIREN_TEMPLATE = ['CV']", source)
        self.assertIn('MAP_SIREN_HAS_BOSS_ICON_SMALL = True', source)
        self.assertIn('MOVABLE_ENEMY_TURN = (2, 3)', source)

    def test_no_spawn_overrides_first_stage(self):
        source = self.generate(chapter(1), chapter(2, refresh=0))
        self.assertIn('MAP_HAS_SIREN = False', source)
        self.assertIn('MAP_SIREN_HAS_BOSS_ICON_SMALL = False', source)
        self.assertIn('MAP_HAS_MOVABLE_ENEMY = False', source)
        self.assertNotIn('self.clear_siren()', source)
