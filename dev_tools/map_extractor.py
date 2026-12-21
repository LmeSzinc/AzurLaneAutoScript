import math
import os
import re

"""
This an auto-tool to extract map files used in Alas.
"""

DIC_SIREN_NAME_CHI_TO_ENG = {
    # Siren Winter's Crown, Fallen Wings
    'sairenquzhu': 'DD',
    'sairenqingxun': 'CL',
    'sairenzhongxun': 'CA',
    'sairenzhanlie': 'BB',
    'sairenhangmu': 'CV',
    'sairenqianting': 'SS',

    # Siren cyan
    'sairenquzhu_i': 'DD',
    'sairenqingxun_i': 'CL',
    'sairenzhongxun_i': 'CA',
    'sairenzhanlie_i': 'BB',
    'sairenhangmu_i': 'CV',
    'sairenqianting_i': 'SS',

    # Siren red
    'sairenquzhu_M': 'DD',
    'sairenqingxun_M': 'CL',
    'sairenzhongxun_M': 'CAred',
    'sairenzhanlie_M': 'BBred',
    'sairenhangmu_M': 'CV',
    'sairenqianting_M': 'SS',

    # Scherzo of Iron and Blood
    'aruituosha': 'Arethusa',
    'xiefeierde': 'Sheffield',
    'duosaitejun': 'Dorsetshire',
    'shengwang': 'Renown',
    'weiershiqinwang': 'PrinceOfWales',

    # Universe in Unison
    'edu_idol': 'LeMalinIdol',
    'daiduo_idol': 'DidoIdol',
    'daqinghuayu_idol': 'AlbacoreIdol',
    'baerdimo_idol': 'BaltimoreIdol',
    'kelifulan_idol': 'ClevelandIdol',
    'xipeier_idol': 'HipperIdol',
    'sipeibojue_5': 'SpeeIdol',
    'luoen_idol': 'RoonIdol',
    'guanghui_idol': 'IllustriousIdol',

    # Vacation Lane
    'maliluosi_doa': 'MarieRoseDOA',
    'haixiao_doa': 'MisakiDOA',
    'xia_doa': 'KasumiDOA',
    'zhixiao_doa': 'NagisaDOA',

    # The Enigma and the Shark
    'nvjiang': 'Amazon',

    # Inverted Orthant
    'luodeni': 'Rodney',
    'huangjiafangzhou': 'ArkRoyal',
    'jingang': 'Kongo',
    'shancheng': 'Yamashiro',
    'z24': 'Z24',
    'niulunbao': 'Nuremberg',
    'longqibing': 'Carabiniere',
    # siren_ii has purple lightning around
    # Detect area of DD and CL are not effected
    'sairenquzhu_ii': 'DD',
    'sairenqingxun_ii': 'CL',
    'sairenzhongxun_ii': 'CAlightning',
    'sairenzhanlie_ii': 'BBlightning',
    'sairenhangmu_ii': 'CVlightning',
    'qinraozhe': 'Intruder',
    'xianghe': 'Shokaku',
    'ruihe': 'Zuikaku',
    'shitelasai': 'PeterStrasser',

    # Empyreal Tragicomedy
    'teluntuo': 'Trento',
    'lituoliao': 'Littorio',
    'jianyu': 'Swordfish',  # Not siren but movable enemy

    # Ashen Simulacrum
    'shengdiyage': 'SanDiego',
    'weiqita': 'Wichita',
    'yalisangna': 'Arizona',
    'liekexingdun': 'Lexington',
    'tiaoyu': 'Dace',

    # Daedalian Hymn
    'geluosite': 'Gloucester',
    'yueke': 'York',
    'yanzhan': 'Warspite',
    'naerxun': 'Nelson',
    'kewei': 'Formidable',
    'guanghui': 'Illustrious',

    # Mirror Involution
    # Note: In this event, sirens are covered by fog
    'duwei': 'Dewey',
    'haman': 'Hammann',
    'yatelanda': 'Atlanta',
    'beianpudun': 'Northampton',

    # Swirling Cherry Blossoms
    'xia': 'Kasumi',
    'xiang': 'Hibiki',
    'guinu': 'Kinu',
    'moye': 'Maya',
    'yishi': 'Ise',
    'sunying': 'Junyo',

    # Skybound Oratorio
    'aerjiliya': 'Algerie',
    'jialisuoniye': 'LaGalissonniere',
    'wokelan': 'Vauquelin',

    # Crimson Echoes
    'xili': 'Yuudachi',
    'shentong': 'Jintsuu',
    'niaohai': 'Choukai',
    'wudao': 'Kirishima',
    'canglong': 'Souryuu',

    # Tower of Transcendence
    'sairenquzhu_6': 'DD',
    'sairenqingxun_6': 'CL',
    'sairenzhongxun_6': 'CA',
    'sairenzhanlie_6': 'BB',
    'sairenhangmu_6': 'CV',

    # Northern Overture Rerun
    'ganraozhe': 'Intruder',

    # Abyssal Refrain
    'lingmin': 'Soobrazitelny',
    'jifu': 'Kiev',
    'fuerjia': 'Volga',

    # Aurora Noctis
    'U81': 'U81',
    'U101': 'U101',
    'U522': 'U522',
    'deyizhi': 'Deutschland',
    'tierbici': 'Tirpitz',
    'genaisennao': 'Gneisenau',
    'shaenhuosite': 'Scharnhorst',
    'sipeibojue': 'Spee',
    'U73': 'U73',

    # Rondo at Rainbow's End
    'z2': 'Z2',
    'laibixi': 'Leipzig',
    'ougen': 'PrinzEugen',
    'sairenqianting_ii': 'SS',
    'sairenboss11': 'Compiler',

    # Pledge of the Radiant Court
    'sizhannvshen': 'Bellona',
    'fuchou': 'Revenge',

    # Aquilifer's Ballade
    'tianhou_ghost': 'Juno_ghost',
    'haiwangxing_ghost': 'Neptune_ghost',
    'lemaer_ghost': 'LeMars_ghost',
    'jingjishen_ghost': 'Hermes_ghost',
    'qiubite_ghost': 'Jupiter_ghost',

    # Aquilifer's Ballade
    'z46': 'Z46',
    'haiyinlixi': 'PrinzHeinrich',
    'qibolin': 'GrafZeppelin',
    'magedebao': 'Magdeburg',
    'adaerbote': 'PrinzAdalbert',
    'weixi': 'Weser',
    'wuerlixi': 'UlrichVonHutten',

    # Violet Tempest Blooming Lycoris
    'ruoyue': 'Wakaba',
    'liangyue': 'Suzutsuki',
    'shenxue': 'Miyuki',
    'qifeng': 'Hatakaze',
    'yuhei': 'Haguro',
    'birui': 'Hiei',
    'zhenming': 'Haruna',
    'chicheng': 'Akagi',
    'jiahe': 'Kaga',
    'sanli': 'Mikasa',
    'changmen': 'Nagato',
    'jiuyun': 'Sakawa',
    'qiansui': 'Chitose',
    'qiandaitian': 'Chiyoda',
    'longfeng': 'Ryuuhou',
    'chunyue': 'Harutsuki',
    'jiangfeng': 'Kawakaze',

    # The Alchemist and the Archipelago of Secrets
    'lianjin_sairenquzhu': 'DDalchemist',
    'lianjin_sairenqingxun': 'CLalchemist',
    'lianjin_sairenzhongxun': 'CAalchemist',
    'lianjin_sairenzhanlie': 'BBalchemist',
    'lianjin_sairenhangmu': 'CValchemist',

    # Parallel Superimposition
    'sairenboss15': 'SirenBoss15',
    'sairenboss16': 'SirenBoss16',

    # Revelations of Dust
    'xiafei': 'Joffre',
    'lemaer': 'LeMars',

    # Confluence of Nothingness
    'shenyuanboss4': 'AbyssalBoss4',
    'shenyuanboss4_alter': 'AbyssalBoss4',
    'shenyuanboss5': 'AbyssalBoss5',
    'shenyuanboss5_alter': 'AbyssalBoss5',
    'sairenquzhu_m': 'DD',
    'sairenqingxun_m': 'CL',
    'sairenzhongxun_m': 'CAred',
    'sairenzhanlie_m': 'BBred',
    'sairenhangmu_m': 'CV',
    'sairenqianting_m': 'SS',

    # The Fool's Scales
    'sairenboss18': 'SirenBoss18',
    'sairenboss19': 'SirenBoss19',
    'srjiaohuangjijia': 'Dilloy',

    # Effulgence Before Eclipse
    'chuyue': 'Hatsuzuki',
    'zhaozhi': 'Asanagi',
    'ruifeng': 'Zuiho',

    'shanluan_sairenquzhu': 'SK_DD',
    'shanluan_sairenqingxun': 'SK_CL',
    'shanluan_sairenzhongxun': 'SK_CA',
    'shanluan_sairenzhanlie': 'SK_BB',
    'shanluan_sairenhangmu': 'SK_CV',

    # Light-Chasing Sea of Stars
    'sairenboss10': 'Sirenboss10',
    'UDFsairen_baolei_2': 'UDFFortress2',

    # Heart-Linking Harmony
    'lafei_6': 'Laffey6',
    'tashigan_idol': 'TashkentIdol',
    'xiefeierde_idol': 'SheffieldIdol',
    'yilishabai_3': 'Elizabeth3',
    'jiasikenie_idol': 'GascogneIdol',
    'dafeng_idol': 'TaihouIdol',

    # Interlude of Illusions
    'tianlangxing': 'Sirius',
    'daiduo': 'Dido',
    'z23_g': 'Z23_g',
    'laibixi_g': 'Leipzig_g',
    'pangpeimagenuo': 'PompeoMagno',
    'aerfuleiduo': 'AlfredoOriani',
    'guogan': 'LAudacieux',
    'dipulaikesi': 'Dupleix',

    # Windborne Steel Wings
    'qinraozhe_IV': 'Intruder',
    'tiancheng_m_quzhu': 'AmagiMasked',
    'tiancheng_m_qingxun': 'AmagiMasked',
    'tiancheng_m_zhongxun': 'AmagiMasked',
    'tiancheng_m_zhanlie': 'AmagiMasked',
    'tiancheng_m_hangmu': 'AmagiMasked',

    # Tempesta and the Sleeping Sea
    'hemuhao': 'Amity',
    'pucimaosi': 'Portsmouth',
    'mali': 'MaryCeleste',
    'fengfan_haigu03': 'fengfanhaigu03',

    # Dangerous Inventions Incoming
    'tolove_renxing01': 'ToLoveNana01',
    'tolove_renxing02': 'ToLoveYui02',
    'tolove_renxing03': 'ToLoveNana03',
    'tolove_renxing04': 'ToLoveHaruna04',
    'tolove_renxing05': 'ToLoveGoldenDarkness05',

    # Paradiso of Shackled Light
    'boerzhanuo_alter': 'BolzanoAlter',
    'kaisa_alter': 'CesareAlter',
    'teluntuo_alter': 'TrentoAlter',
    'sairenboss26': 'SirenBoss26',
    'sairenboss25': 'SirenBoss25',

    # A Rose on the High Tower
    'shengli': 'Victorious',
    'huangjiaxiangshu': 'RoyalOak',

    # The Alchemist and the Tower of Horizons
    'lianjin_II_sairenquzhu': 'DDalchemist2',
    'lianjin_II_sairenqingxun': 'CLalchemist2',
    'lianjin_II_sairenzhongxun': 'CAalchemist2',
    'lianjin_II_sairenzhanlie': 'BBalchemist2',
    'lianjin_II_sairenhangmu': 'CValchemist2',

    # Secrets of the Abyss
    'jiulaimu_ruanniguai': 'Jiulaimu_Mud',
    'jiulaimu_shixianggui': 'Jiulaimu_Statue',
    'jiulaimu_emo': 'Jiulaimu_Demon',
    'youlin_ylsb': 'Jiulaimu_Ghost',

    # A Note Through the Firmament
    'unknownV_boss_star': 'Vboss_Star',
    'unknownV_boss_hermit': 'Vboss_Hermit',
    'unknownV_boss_lovers': 'Vboss_Lovers',
    'unknownV_boss_chariot': 'Vboss_Chariot',

    # Vacation Lane – Beachside Brilliance (event_20260417_cn)
    'bulaimodun': 'Bremerton',
    'fushun_g': 'FuShunG',
    'lafeier': 'Raffaello',
    'huangjiafangzhou_g': 'ArkRoyalG',
    'chaijun': 'Cheshire',
    'naximofu': 'Nakhimov',
    'liekexingdunII': 'Lexington2',
    'yuekechengII': 'Yorktown2',

    # Miracle by Midnight
    'youeryuan_boss03': 'MeowfficerBust_Playtime',
    'youeryuan_boss04': 'MeowfficerBust_Hobbies',
    'youeryuan_boss05': 'MeowfficerBust_Studying',

    # Depths of the Astrarium
    'haorenlichade_m_zhanlie': 'BonhommeRichard_BB',
    'haorenlichade_m_hangmu': 'BonhommeRichard_CV',
    'haorenlichade_m_qianting': 'BonhommeRichard_SS',

    # Tempesta and the Corridor of Fog
    'fengfan_lingti_boss02': 'TempestaGhostBoss02',

    # To You, My Hero
    'kaiersheng_alter': 'KersaintAlter',
    'mingyunnvshen_alter': 'FortuneAlter',
    'fuxu_alter': 'FochAlter',
    'dunkeerke_alter': 'DunkerqueAlter',
}


def chapter_geometry(theme, canvas_height):
    """LevelGrid.initDrag geometry, before any input backend or ALAS grid fitting."""
    # LuaLoader decodes positional Lua arrays as zero-based dictionaries.
    if isinstance(theme, dict):
        theme = [theme.get(i) for i in range(9)]
    if not isinstance(theme, (list, tuple)) or len(theme) < 9 or not all(
            type(v) in (int, float) and math.isfinite(v) for v in theme[1:9]):
        raise ValueError('Invalid ChapterTheme geometry')
    angle, fov, _, offset_y, width, height, gap_x, gap_y = theme[1:9]
    if not (0 <= angle < 90 and 0 < fov < 180 and width + gap_x > 0 and height + gap_y > 0):
        raise ValueError('Invalid ChapterTheme camera or pitch')
    a = math.radians(angle)
    distance = canvas_height / 2 / math.tan(math.radians(fov) / 2)
    # LevelGrid.initDrag dots MapDefaultPos + offset with (0, -sin(a), -cos(a)).
    # X shifts the drag bounds but drops out of the rate for an unclamped camera.
    drag = 1 - ((1000 - offset_y) * math.sin(a) + 1000 * math.cos(a)) / distance
    drag = min(1, max(0, drag))
    if drag <= 0:
        raise ValueError('ChapterTheme outside supported projection')
    return a, distance, drag, width + gap_x, height + gap_y


def tile_drag_pixels(theme, screen=(1280, 720), canvas=(1920, 1080)):
    """Effective screen delta for one cell on each axis before edge clamping.

    Supply the actual LevelMain rect as canvas for other aspect ratios.
    """
    if min(*screen, *canvas) <= 0:
        raise ValueError('Screen and canvas dimensions must be positive')
    a, _, drag, pitch_x, pitch_y = chapter_geometry(theme, canvas[1])
    # AddDragFunc divides vertical movement by cos(angle). Invert that here.
    return (pitch_x * screen[0] / canvas[0] / drag,
            pitch_y * screen[1] / canvas[1] * math.cos(a) / drag)


def projected_swipe_base(theme):
    """Estimate View.load's grid spans in screen pixels with the fleet centered."""
    angle, focal, _, pitch_x, pitch_y = chapter_geometry(theme, 1080)
    # LevelGrid.cameraFocus centers the fleet on a plane at local Z = -1000.
    depth = focal - 1000 / math.cos(angle)
    if depth <= 0:
        raise ValueError('ChapterTheme outside supported projection')

    def project(x, y):
        scale = focal / (depth - y * pitch_y * math.sin(angle)) * (720 / 1080)
        return x * pitch_x * scale, y * pitch_y * math.cos(angle) * scale

    # View.load samples around the top-left corner of the centered cell.
    # Perspective gives the vertical segment a small horizontal component.
    return (math.dist(project(-1, -0.5), project(0, -0.5)),
            math.dist(project(-0.5, -1), project(-0.5, 0)))


def swipe_config(theme):
    """Export direct distances and per-control ratios for older clients."""
    from module.config.config_manual import ManualConfig

    x, y = tile_drag_pixels(theme)
    lines = [f'    MAP_SWIPE_DISTANCE = ({x:.3f}, {y:.3f})']
    try:
        base_x, base_y = projected_swipe_base(theme)
    except ValueError:
        # A usable drag distance does not guarantee a visible projected grid.
        return lines
    # Use minitouch as the reference, as in campaign_swipe.get_multiplier.
    # Scale the axes separately to preserve each chapter's projection.
    ref_x, ref_y = ManualConfig.MAP_SWIPE_MULTIPLY_MINITOUCH
    for key in ('MAP_SWIPE_MULTIPLY', 'MAP_SWIPE_MULTIPLY_MINITOUCH', 'MAP_SWIPE_MULTIPLY_MAATOUCH'):
        mx, my = getattr(ManualConfig, key)
        lines.append(f'    {key} = ({x / base_x * mx / ref_x:.3f}, {y / base_y * my / ref_y:.3f})')
    return lines


EXPEDITION_DATA_BY_MAP = {}
CHAPTER_SETTING = {}


CHAPTER_SWITCH_LAYOUTS = {
    ('part1', 'part2', 'sp', 'ex'): 'MAP_CHAPTER_SWITCH_20241219',
    ('normal', 'advanced', 'sp', 'ex'): 'MAP_CHAPTER_SWITCH_20241219',
    ('normal', 'material', 'sp', 'ex'): 'MAP_CHAPTER_SWITCH_20241219',
    ('normal', 'sp'): 'MAP_CHAPTER_SWITCH_20241219_SP',
    ('normal', 'sp', 'ex'): 'MAP_CHAPTER_SWITCH_20241219_SPEX',
}


def chapter_switch_config(map_data, maps):
    """Reproduce the ordered sidebar of MapBuilderSPFull and MapBuilderSPSeriesFull."""
    activity = map_data.get('on_activity')
    if not activity or map_data.get('ui_type') not in (10, 12, 13, 14, 15):
        return None

    # Hard maps share a tab with their normal counterpart. Keep EX even when
    # the chapter exporter skips it, since it changes the other buttons' positions.
    prefix = 'levelscene_mapselect_'
    tabs = []
    for item in maps.values():
        if item.get('on_activity') != activity or item.get('type') == 5:
            continue
        name = item.get('map_name') or ''
        if not name.startswith(prefix):
            return None
        tabs.append(name[len(prefix):])
    return CHAPTER_SWITCH_LAYOUTS.get(tuple(tabs))


def stage_ui_config(chapter, map_data):
    """Match the map builder and the difficulty group passed to LevelInfoSPView."""
    ui_type = map_data.get('ui_type')
    config = {}
    switch = chapter_switch_config(map_data, EXPEDITION_DATA_BY_MAP)
    if switch:
        config[switch] = True

    # SP, SPFull, AtelierYumia, EXSP and SPSeriesRecrew use these entrance markers.
    if ui_type in (9, 10, 13, 14, 15):
        config['STAGE_ENTRANCE'] = ['half', '20240725']

    # Only MapBuilderSP, MapBuilderSPSeries and their subclasses pass chapterGroups.
    # A normal map can also have groups (e.g. 1830001) but opens LevelInfoView.
    if ui_type in (9, 10, 11, 12, 13, 14, 15):
        for group in (map_data.get('chapterGroups') or {}).values():
            if chapter['id'] in group.values():
                config['MAP_HAS_MODE_SWITCH'] = len(group) > 1
                break
    return config


class MapData:
    dic_grid_info = {
        0: '--',
        1: 'SP',
        2: 'MM',
        3: 'MA',
        4: 'Me',  # This grid 100% spawn enemy?
        6: 'ME',
        8: 'MB',
        12: 'MS',
        16: '__',
        100: '++',  # Dock in Empyreal Tragicomedy
    }

    def __init__(self, data, data_loop):
        import numpy as np
        from module.base.utils import location2node

        self.data = data
        self.data_loop = data_loop
        self.chapter_name = data['chapter_name'].replace('–', '-')
        self.name = data['name']
        self.profiles = data['profiles']
        self.map_id = data['id']
        # Daily SP limits and stages that disappear after a single clear.
        self.MAP_IS_ONE_TIME_STAGE = data.get('count') == 1 or (
            CHAPTER_SETTING.get(self.map_id, {}).get('hide') == 1 and data.get('progress_boss') == 100
        )
        self.stage_ui = stage_ui_config(data, EXPEDITION_DATA_BY_MAP.get(data.get('map'), {}))

        try:
            events = MAP_EVENT_LIST.get(self.map_id, {})
            self.event_enemy_data = self.extract_event_enemy_data(data, events.get('event_list', {}))
            self.event_enemy_data_loop = self.extract_event_enemy_data(data_loop, events.get('event_list_loop', {}))

            self.spawn_data = self.parse_spawn_data(data, self.event_enemy_data)
            if data_loop is not None:
                self.spawn_data_loop = self.parse_spawn_data(data_loop, self.event_enemy_data_loop)
                if len(self.spawn_data) == len(self.spawn_data_loop) \
                        and all([s1 == s2 for s1, s2 in zip(self.spawn_data, self.spawn_data_loop)]):
                    self.spawn_data_loop = None
            else:
                self.spawn_data_loop = None

            # map_data
            # {0: {0: 6, 1: 8, 2: False, 3: 0}, ...}
            self.map_data = self.parse_map_data(data['grids'], self.event_enemy_data)
            self.shape = tuple(np.max(list(self.map_data.keys()), axis=0))
            if self.data_loop is not None:
                self.map_data_loop = self.parse_map_data(data_loop['grids'], self.event_enemy_data_loop)
                if self.map_data == self.map_data_loop:
                    self.map_data_loop = None
            else:
                self.map_data_loop = None

            # portal
            self.portal = []
            # if self.map_id in MAP_EVENT_LIST:
            #     for event_id in MAP_EVENT_LIST[self.map_id]['event_list'].values():
            #         event = MAP_EVENT_TEMPLATE[event_id]
            #         for effect in event['effect'].values():
            #             if effect[0] == 'jump':
            #                 address = event['address']
            #                 address = location2node((address[1], address[0]))
            #                 target = location2node((effect[2], effect[1]))
            #                 self.portal.append((address, target))

            # land_based
            # land_based = {{6, 7, 1}, ...}
            # Format: {y, x, rotation}
            land_based_rotation_dict = {1: 'up', 2: 'down', 3: 'left', 4: 'right'}
            self.land_based = []
            if isinstance(data['land_based'], dict):
                for lb in data['land_based'].values():
                    y, x, r = lb.values()
                    if r not in land_based_rotation_dict:
                        continue
                    self.land_based.append([location2node((x, y)), land_based_rotation_dict[r]])

            # config
            siren_icons = []
            self.MAP_SIREN_HAS_BOSS_ICON_SMALL = False
            self.MOVABLE_ENEMY_TURN = set()
            # Clear mode can spawn different sirens (e.g. Aquilifer's Ballade).
            for chapter in (data, data_loop):
                if chapter is None or not any(chapter['ai_refresh'].values()):
                    continue
                for siren_id in (chapter['ai_expedition_list'] or {}).values():
                    if siren_id == 1:
                        continue
                    exped_data = EXPECTATION_DATA.get(siren_id, {})
                    turn = int(exped_data.get('ai_mov', 2))
                    if turn > 0:
                        self.MOVABLE_ENEMY_TURN.add(turn)
                    # Only DynamicEggCellView draws enemy_elite. DynamicChampionCellView
                    # uses a Spine model even for type 95 (e.g. Tempesta T6).
                    if exped_data.get('type') == 95 and exped_data.get('icon_type') == 1:
                        self.MAP_SIREN_HAS_BOSS_ICON_SMALL = True
                        continue
                    siren_icons.append(exped_data.get('icon', str(siren_id)))
            self.fixed_sirens = self.fixed_event_sirens(self.event_enemy_data)
            self.fixed_sirens_loop = self.fixed_event_sirens(self.event_enemy_data_loop) if data_loop else self.fixed_sirens
            siren_icons.extend(self.fixed_sirens.values())
            siren_icons.extend(self.fixed_sirens_loop.values())
            self.MAP_SIREN_TEMPLATE = list(dict.fromkeys(
                DIC_SIREN_NAME_CHI_TO_ENG.get(icon, icon) for icon in siren_icons
            ))
            self.MAP_HAS_SIREN = bool(self.MAP_SIREN_HAS_BOSS_ICON_SMALL or self.MAP_SIREN_TEMPLATE)
            self.MAP_HAS_MOVABLE_ENEMY = bool(self.MOVABLE_ENEMY_TURN)
            self.MAP_HAS_MAP_STORY = len(data['story_refresh_boss']) > 0
            self.MAP_HAS_FLEET_STEP = bool(data['is_limit_move'])
            self.MAP_HAS_AMBUSH = bool(data['is_ambush']) or bool(data['is_air_attack'])
            self.MAP_HAS_MYSTERY = sum([b.get('mystery', 0) for b in self.spawn_data]) > 0
            self.MAP_HAS_PORTAL = bool(len(self.portal))
            self.MAP_HAS_LAND_BASED = bool(len(self.land_based))
            for n in range(1, 4):
                self.__setattr__(f'STAR_REQUIRE_{n}', data[f'star_require_{n}'])
        except Exception as e:
            for k, v in data.items():
                print(f'{k} = {v}')
            raise e

    def __str__(self):
        return f'{self.map_id} {self.chapter_name} {self.name}'

    __repr__ = __str__

    def parse_map_data(self, grids, event_enemy_data=None):
        from module.base.utils import location2node

        map_data = {}
        offset_y = min([grid[0] for grid in grids.values()])
        offset_x = min([grid[1] for grid in grids.values()])
        for grid in grids.values():
            loca = (grid[1] - offset_x, grid[0] - offset_y)
            if not grid[2]:
                info = '++'
            else:
                info = self.dic_grid_info.get(grid[3], '??')
            if info == '??':
                print(f'Unknown grid info. grid={location2node(loca)}, info={grid[3]}')
            map_data[loca] = info
        for wave in event_enemy_data or []:
            for location, siren in wave:
                map_data[location] = 'MS' if siren else 'ME'

        return map_data

    @staticmethod
    def parse_spawn_data(data, event_enemy_data=None):
        try:
            battle_count = max(data['boss_refresh'], max(data['enemy_refresh'].keys()))
        except ValueError:
            battle_count = 0
        spawn_data = [{'battle': index} for index in range(battle_count + 1)]

        for index, count in data['enemy_refresh'].items():
            if count:
                spawn = spawn_data[index]
                spawn['enemy'] = spawn.get('enemy', 0) + count
        for index, wave in enumerate(event_enemy_data or []):
            for _, siren in wave:
                key = 'siren' if siren else 'enemy'
                spawn = spawn_data[index]
                spawn[key] = spawn.get(key, 0) + 1
        if ''.join([str(item) for item in data['elite_refresh'].values()]) != '100':  # Some data is incorrect
            for index, count in data['elite_refresh'].items():
                if count:
                    spawn = spawn_data[index]
                    spawn['enemy'] = spawn.get('enemy', 0) + count
        for index, count in data['ai_refresh'].items():
            if count:
                spawn = spawn_data[index]
                spawn['siren'] = spawn.get('siren', 0) + count
        for index, count in data['box_refresh'].items():
            # Hard mode loops can retain box spawns beyond the last battle.
            if count and index < len(spawn_data):
                spawn = spawn_data[index]
                spawn['mystery'] = spawn.get('mystery', 0) + count
        try:
            spawn_data[data['boss_refresh']]['boss'] = 1
        except IndexError:
            pass

        return spawn_data

    @staticmethod
    def extract_event_enemy_data(chapter, events):
        """Return waves of (map position, fixed siren icon or None)."""
        if not chapter or not events:
            return []
        grids = chapter['grids'].values()
        top = min(grid[0] for grid in grids)
        left = min(grid[1] for grid in grids)
        waves = []
        for event_id in events.values():
            event = MAP_EVENT_TEMPLATE[event_id]
            for effect in event['effect'].values():
                if effect[0] != 'enemy':
                    continue
                wave = []
                for enemy in effect[1].values():
                    expedition = EXPECTATION_DATA.get(enemy[0], {})
                    position = (enemy[1][1] - left, enemy[1][0] - top)
                    # Preinstalled elites have known positions even with an empty ai_refresh.
                    icon = None
                    if not waves and event.get('preinstall') == 3 and expedition.get('type') == 98:
                        icon = expedition.get('icon') or str(enemy[0])
                    wave.append((position, icon))
                waves.append(wave)
        return waves

    @staticmethod
    def fixed_event_sirens(waves):
        return {pos: icon for pos, icon in waves[0] if icon} if waves else {}

    def map_file_name(self):
        name = self.chapter_name.replace('-', '_').lower()
        if name[0].isdigit():
            name = f'campaign_{name}'
        return name + '.py'

    def get_file_lines(self, has_modified_campaign_base):
        """
        Args:
            has_modified_campaign_base (bool): If target folder has modified campaign_base.py

        Returns:
            list(str): Python code in map file.
        """
        from module.base.utils import location2node
        from module.logger import logger
        from module.map.utils import camera_2d, camera_spawn_point, get_map_active_area

        if IS_WAR_ARCHIVES:
            base_import = 'from ..campaign_war_archives.campaign_base import CampaignBase'
        elif has_modified_campaign_base:
            base_import = 'from .campaign_base import CampaignBase'
        else:
            base_import = 'from module.campaign.campaign_base import CampaignBase'

        header = f"""
            {base_import}
            from module.map.map_base import CampaignMap
            from module.map.map_grids import SelectedGrids, RoadGrids
            from module.logger import logger
        """
        lines = []

        # Import
        for head in header.strip().split('\n'):
            lines.append(head.strip())
        if self.chapter_name[-1].isdigit():
            chap, stage = self.chapter_name[:-1], self.chapter_name[-1]
            if stage != '1':
                lines.append(f'from .{chap.lower()}1 import Config as ConfigBase')
        lines.append('')

        # Map
        lines.append(f'MAP = CampaignMap(\'{self.chapter_name}\')')
        lines.append(f'MAP.shape = \'{location2node(self.shape)}\'')
        camera_data = camera_2d(get_map_active_area(self.map_data), sight=(-3, -1, 3, 2))
        lines.append(
            f'MAP.camera_data = {[location2node(loca) for loca in camera_data]}')
        camera_sp = camera_spawn_point(camera_data, sp_list=[k for k, v in self.map_data.items() if v == 'SP'])
        lines.append(f'MAP.camera_data_spawn_point = {[location2node(loca) for loca in camera_sp]}')
        if self.MAP_HAS_PORTAL:
            lines.append(f'MAP.portal_data = {self.portal}')
        lines.append('MAP.map_data = \"\"\"')
        for y in range(self.shape[1] + 1):
            lines.append('    ' + ' '.join([self.map_data.get((x, y), '??') for x in range(self.shape[0] + 1)]))
        lines.append('\"\"\"')
        if self.map_data_loop is not None:
            lines.append('MAP.map_data_loop = \"\"\"')
            for y in range(self.shape[1] + 1):
                lines.append('    ' + ' '.join([self.map_data_loop[(x, y)] for x in range(self.shape[0] + 1)]))
            lines.append('\"\"\"')
        lines.append('MAP.weight_data = \"\"\"')
        for y in range(self.shape[1] + 1):
            lines.append('    ' + ' '.join(['50'] * (self.shape[0] + 1)))
        lines.append('\"\"\"')
        if self.MAP_HAS_LAND_BASED:
            lines.append(f'MAP.land_based_data = {self.land_based}')
        lines.append('MAP.spawn_data = [')
        for battle in self.spawn_data:
            lines.append('    ' + str(battle) + ',')
        lines.append(']')
        if self.spawn_data_loop is not None:
            lines.append('MAP.spawn_data_loop = [')
            for battle in self.spawn_data_loop:
                lines.append('    ' + str(battle) + ',')
            lines.append(']')
        for y in range(self.shape[1] + 1):
            lines.append(', '.join([location2node((x, y)) for x in range(self.shape[0] + 1)]) + ', \\')
        lines.append('    = MAP.flatten()')
        lines.append('')
        lines.append('')

        # Config
        if self.chapter_name[-1].isdigit():
            chap, stage = self.chapter_name[:-1], self.chapter_name[-1]
            if stage != '1':
                lines.append('class Config(ConfigBase):')
            else:
                lines.append('class Config:')
        else:
            lines.append('class Config:')
        lines.append('    # ===== Start of generated config =====')
        for key, value in self.stage_ui.items():
            lines.append(f'    {key} = {value!r}')
        # Later stages inherit Config from stage 1, including its detection settings.
        lines.append(f'    MAP_IS_ONE_TIME_STAGE = {self.MAP_IS_ONE_TIME_STAGE}')
        lines.append(f'    MAP_SIREN_TEMPLATE = {self.MAP_SIREN_TEMPLATE}')
        lines.append(f'    MAP_SIREN_HAS_BOSS_ICON_SMALL = {self.MAP_SIREN_HAS_BOSS_ICON_SMALL}')
        lines.append(f'    MAP_HAS_SIREN = {self.MAP_HAS_SIREN}')
        lines.append(f'    MAP_HAS_MOVABLE_ENEMY = {self.MAP_HAS_MOVABLE_ENEMY}')
        if self.MAP_HAS_MOVABLE_ENEMY:
            lines.append(f'    MOVABLE_ENEMY_TURN = {tuple(sorted(self.MOVABLE_ENEMY_TURN))}')
        lines.append(f'    MAP_HAS_MAP_STORY = {self.MAP_HAS_MAP_STORY}')
        lines.append(f'    MAP_HAS_FLEET_STEP = {self.MAP_HAS_FLEET_STEP}')
        lines.append(f'    MAP_HAS_AMBUSH = {self.MAP_HAS_AMBUSH}')
        lines.append(f'    MAP_HAS_MYSTERY = {self.MAP_HAS_MYSTERY}')
        if self.MAP_HAS_PORTAL:
            lines.append(f'    MAP_HAS_PORTAL = {self.MAP_HAS_PORTAL}')
        if self.MAP_HAS_LAND_BASED:
            lines.append(f'    MAP_HAS_LAND_BASED = {self.MAP_HAS_LAND_BASED}')
        for n in range(1, 4):
            if self.__getattribute__(f'STAR_REQUIRE_{n}') != n:
                lines.append(f'    STAR_REQUIRE_{n} = 0')
        # Mask any inherited stage-1 distance when geometry is absent or invalid.
        swipe = ['    MAP_SWIPE_DISTANCE = None']
        if 'theme' in self.data:
            try:
                swipe = swipe_config(self.data['theme'])
            except ValueError as exc:
                logger.warning(f'{self.chapter_name} ({self.map_id}) skipped swipe estimation: {exc}')
        lines.extend(swipe)
        lines.append('    # ===== End of generated config =====')
        lines.append('')
        lines.append('')

        # Campaign
        battle = self.data["boss_refresh"]
        lines.append('class Campaign(CampaignBase):')
        lines.append('    MAP = MAP')
        lines.append(f'    ENEMY_FILTER = \'{ENEMY_FILTER}\'')
        lines.append('')
        if self.fixed_sirens or self.fixed_sirens_loop:
            lines.append('    def map_data_init(self, map_):')
            lines.append('        super().map_data_init(map_)')
            for pos in sorted(self.fixed_sirens.keys() | self.fixed_sirens_loop.keys()):
                icon = self.fixed_sirens.get(pos) or self.fixed_sirens_loop[pos]
                value = 'True'
                if pos not in self.fixed_sirens:
                    value = 'self.map_is_clear_mode'
                elif pos not in self.fixed_sirens_loop:
                    value = 'not self.map_is_clear_mode'
                lines.append(f'        {location2node(pos)}.is_siren = {value}  # {icon}')
            lines.append('')
        lines.append('    def battle_0(self):')
        if self.MAP_HAS_SIREN:
            lines.append('        if self.clear_siren():')
            lines.append('            return True')
        preserve = self.data["boss_refresh"] - 5 if battle >= 5 else 0
        lines.append(f'        if self.clear_filter_enemy(self.ENEMY_FILTER, preserve={preserve}):')
        lines.append('            return True')
        lines.append('')
        lines.append('        return self.battle_default()')
        lines.append('')
        if battle >= 6:
            lines.append('    def battle_5(self):')
            if self.MAP_HAS_SIREN:
                lines.append('        if self.clear_siren():')
                lines.append('            return True')
            preserve = 0
            lines.append(f'        if self.clear_filter_enemy(self.ENEMY_FILTER, preserve={preserve}):')
            lines.append('            return True')
            lines.append('')
            lines.append('        return self.battle_default()')
            lines.append('')
        lines.append(f'    def battle_{self.data["boss_refresh"]}(self):')
        if battle >= 5:
            lines.append('        return self.fleet_boss.clear_boss()')
        else:
            lines.append('        return self.clear_boss()')

        return lines

    def write(self, path):
        file = os.path.join(path, self.map_file_name())
        has_modified_campaign_base = os.path.exists(os.path.join(path, 'campaign_base.py'))
        if has_modified_campaign_base:
            print('Using existing campaign_base.py')
        if os.path.exists(file):
            if OVERWRITE:
                print(f'Delete file: {file}')
                os.remove(file)
            else:
                print(f'File exists: {file}')
                return False
        print(f'Extract: {file}')
        with open(file, 'w') as f:
            for text in self.get_file_lines(has_modified_campaign_base=has_modified_campaign_base):
                f.write(text + '\n')


class ChapterTemplate:
    def __init__(self):
        pass

    def get_chapter_by_name(self, name, select=False):
        """
        11004 (map id) --> 10-4 Hard
        ↑-- ↑
        | | +-- stage index
        | +---- chapter index
        +------ 1 for hard, 0 for normal

        1140017 (map id) --> Iris of Light and Dark D2
        ---  ↑↑
         ↑   |+-- stage index
         |   +--- chapter index
         +------- event index, >=210 for war achieve

        Args:
            name (str, int): A keyword from chapter name, such as '短兵相接', '正义的怒吼'
                Or map_id such as 702, 1140017
            select (bool): False means only extract this map, True means all maps from this event

        Returns:
            list(MapData):
        """
        def is_extra(name):
            name = name.lower().replace('.', '')
            return name in ['extra', 'ex']

        print('<<< SEARCH MAP >>>')
        name = name.strip()
        name = int(name) if name.isdigit() else name
        print(f'Searching: {name}')
        if isinstance(name, str):
            maps = []
            for map_id, data in DATA.items():
                if not isinstance(map_id, int) or is_extra(data['chapter_name']):
                    continue
                if not re.search(name, data['name']):
                    continue
                data = MapData(data, DATA_LOOP.get(map_id, None))
                print(f'Found map: {data}')
                maps.append(data)
        else:
            data = MapData(DATA[name], DATA_LOOP.get(name, None))
            print(f'Found map: {data}')
            maps = [data]

        if not len(maps):
            print('No maps found')
            return []
        print('')

        print('<<< SELECT MAP >>>')

        def get_event_id(map_id):
            return (map_id - 2100000) // 20 + 21000 if map_id // 10000 == 210 else map_id // 10000

        if select:
            event_id = get_event_id(maps[0].map_id)
            new = []
            for map_id, data in DATA.items():
                if not isinstance(map_id, int) or is_extra(data['chapter_name']):
                    continue
                if get_event_id(data['id']) == event_id:
                    data = MapData(data, DATA_LOOP.get(map_id, None))
                    print(f'Selected: {data}')
                    new.append(data)
            maps = new
        else:
            maps = maps[:1]
            print(f'Selected: {maps[0]}')

        print('')
        return maps

    def extract(self, maps, folder):
        """
        Args:
            maps (list[MapData]):
            folder (str):
        """
        print('<<< CONFIRM >>>')
        print('Please confirm selected the correct maps before extracting.\n'
              'Input any key and press ENTER to continue')
        input()

        if not os.path.exists(folder):
            os.mkdir(folder)
        for data in maps:
            data.write(folder)


"""
This an auto-tool to extract map files used in Alas.

Git clone https://github.com/AzurLaneTools/AzurLaneLuaScripts, to get the decrypted scripts.
Arguments:
    FILE:            Path to your AzurLaneLuaScripts directory
    FOLDER:          Folder to save, './campaign/test'
    KEYWORD:         A keyword in map name, such as '短兵相接' (7-2, zh-CN), 'Counterattack!' (3-4, en-US)
                     Or map id, such as 702 (7-2), 1140017 (Iris of Light and Dark D2)
    SELECT:          True if select all maps in the same event
                     False if extract this map only
    OVERWRITE:       If overwrite existing files
    IS_WAR_ARCHIVES: True if retrieved map is to be
                     adapted for war_archives usage
"""
FILE = '../AzurLaneLuaScripts'
FOLDER = './campaign/event_20261216_cn'
KEYWORD = '2080001'
SELECT = True
OVERWRITE = True
IS_WAR_ARCHIVES = False
ENEMY_FILTER = '1L > 1M > 1E > 1C > 2L > 2M > 2E > 2C > 3L > 3M > 3E > 3C'

if __name__ == '__main__':
    from dev_tools.utils import LuaLoader

    LOADER = LuaLoader(FILE, server='CN')
    DATA = LOADER.load('./sharecfgdata/chapter_template.lua')
    DATA_LOOP = LOADER.load('./sharecfgdata/chapter_template_loop.lua')
    CHAPTER_SETTING = LOADER.load('./sharecfg/chapter_setting.lua')
    EXPEDITION_DATA_BY_MAP = LOADER.load('./sharecfg/expedition_data_by_map.lua')
    MAP_EVENT_LIST = LOADER.load('./sharecfg/map_event_list.lua')
    MAP_EVENT_TEMPLATE = LOADER.load('./sharecfg/map_event_template.lua')
    EXPECTATION_DATA = LOADER.load('./sharecfgdata/expedition_data_template.lua')

    ct = ChapterTemplate()
    ct.extract(ct.get_chapter_by_name(KEYWORD, select=SELECT), folder=FOLDER)
