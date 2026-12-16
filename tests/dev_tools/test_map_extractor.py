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
