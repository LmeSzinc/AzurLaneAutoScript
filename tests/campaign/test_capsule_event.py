import builtins
import os
from datetime import datetime
from types import SimpleNamespace

import pytest

from alas import AzurLaneAutoScript
from module.campaign.campaign_base import CampaignBase
from module.campaign.campaign_event import CampaignEvent
from module.campaign.run import CampaignRun
from module.config.config import AzurLaneConfig, TaskEnd
from module.config.config_generated import GeneratedConfig
from module.config.config_manual import ManualConfig
from module.exception import RequestHumanTakeover
from module.ocr.ocr import Ocr
from module.ui.page import page_event, page_sp


CAPSULE = 'event_20261008_cn'
CAPSULE_DECEMBER = 'event_20261203_cn'
CAPSULES = (CAPSULE, CAPSULE_DECEMBER)
SELECTED = 'event_20250814_cn'
NEW_SELECTED = 'event_20251218_cn'


class Config(ManualConfig, GeneratedConfig):
    SERVER = 'cn'
    is_actual_task = False
    task = SimpleNamespace(command='Event')
    Scheduler_Enable = True
    merge = AzurLaneConfig.merge
    temporary = AzurLaneConfig.temporary

    def override(self, **values):
        self.__dict__.update(values)

    def task_stop(self):
        raise TaskEnd


@pytest.fixture
def app_factory(monkeypatch):
    def create(title='奇渊下的秘密·上篇', page=page_event):
        app = object.__new__(AzurLaneAutoScript)
        app.config, app.device = Config(), SimpleNamespace(image=object())
        app.trace, app.loaded = [], []
        monkeypatch.setattr(CampaignEvent, 'ui_get_current_page', lambda self: page)
        monkeypatch.setattr(CampaignEvent, 'appear', lambda *args, **kwargs: False)
        monkeypatch.setattr(CampaignEvent, 'loop', lambda self, **kwargs: iter([self.device.image]))
        monkeypatch.setattr(Ocr, 'ocr', lambda *args: app.trace.append('ocr') or title)
        monkeypatch.setattr(CampaignBase, 'event_time_limit_triggered', lambda self: app.loaded.append(self) or True)
        directories = {f'./campaign/{folder}' for folder in (*CAPSULES, SELECTED, NEW_SELECTED)}

        def observe(original):
            def call(path):
                if str(path) in directories or str(path).endswith('/sp.py'):
                    app.trace.append(str(path))
                return original(path)
            return call

        monkeypatch.setattr(os, 'listdir', observe(os.listdir))
        monkeypatch.setattr(os.path, 'exists', observe(os.path.exists))
        monkeypatch.setattr(os.path, 'isfile', observe(os.path.isfile))
        return app
    return create


@pytest.mark.parametrize('command', ['event_a', 'event_sp'])
@pytest.mark.parametrize('folder, selected, title, daily_stage', [
    (CAPSULE, SELECTED, '奇渊下的秘密·上篇', 'ht6'),
    (CAPSULE_DECEMBER, SELECTED, '奇渊下的秘密·上篇', 'ht6'),
    (SELECTED, SELECTED, '奇渊下的秘密·上篇', 'ht6'),
    (CAPSULE_DECEMBER, NEW_SELECTED, '复刻响彻于天穹之音·上篇', 'd3'),
])
def test_daily_and_sp_inspect_the_selected_directory_after_recognition(
        app_factory, monkeypatch, command, folder, selected, title, daily_stage):
    app = app_factory(title, page=page_sp)
    app.config.override(Campaign_Event=folder, Campaign_Name='SP', EventDaily_StageFilter='D1>D2>D3',
                        EventDaily_LastStage='D2', Scheduler_NextRun=datetime.max)

    if folder == SELECTED:
        original_import = builtins.__import__
        isfile = os.path.isfile

        def import_module(module, *args, **kwargs):
            assert module != 'module.event.capsule_rerun'
            return original_import(module, *args, **kwargs)

        def check_file(path):
            assert str(path) != f'./campaign/{SELECTED}/campaign_base.py'
            return isfile(path)

        monkeypatch.setattr(builtins, '__import__', import_module)
        monkeypatch.setattr(os.path, 'isfile', check_file)

    with pytest.raises(TaskEnd):
        getattr(app, command)()

    campaign, = app.loaded
    name = daily_stage if command == 'event_a' else 'sp'
    assert type(campaign).__module__ == f'campaign.{selected}.{name}'
    paths = [entry for entry in app.trace if entry != 'ocr']
    assert paths and all(capsule not in path for path in paths for capsule in CAPSULES)
    if folder in CAPSULES:
        assert app.trace[0] == 'ocr' and app.trace.count('ocr') == 1
        assert campaign.config.MAP_EVENT_USE_SP_ENTRANCE
    else:
        assert 'ocr' not in app.trace


@pytest.mark.parametrize('server, title', [
    ('cn', '复刻奇渊下的秘密·上篇'),
    ('tw', '復刻奇淵下的秘密·上篇'),
    ('jp', '淵層界の秘密（復刻）·物語'),
    ('en', 'Secrets of the Abyss Rerun - PT.1'),
])
@pytest.mark.parametrize('folder', CAPSULES)
def test_event_resolves_localized_rerun_titles_before_converting_d3(app_factory, server, title, folder):
    app = app_factory(title)
    app.config.override(SERVER=server, Campaign_Event=folder, Campaign_Name='D3')

    with pytest.raises(TaskEnd):
        app.event()

    campaign, = app.loaded
    assert type(campaign).__module__ == f'campaign.{SELECTED}.ht6'
    assert app.trace.count('ocr') == 1
    assert not campaign.config.MAP_EVENT_USE_SP_ENTRANCE


@pytest.mark.parametrize('server, title', [
    ('cn', '复刻响彻于天穹之音·上篇'),
    ('tw', '復刻響徹於天穹之音·上篇'),
    ('jp', '天穹に響く音謡（復刻）·前編'),
    ('en', 'A Note Through the Firmament Rerun - PT.1'),
])
def test_december_event_loads_the_added_choice_in_each_language(app_factory, server, title):
    app = app_factory(title)
    app.config.override(SERVER=server, Campaign_Event=CAPSULE_DECEMBER, Campaign_Name='D3')

    with pytest.raises(TaskEnd):
        app.event()

    campaign, = app.loaded
    assert type(campaign).__module__ == f'campaign.{NEW_SELECTED}.d3'
    assert campaign.config.Campaign_Event == NEW_SELECTED
    assert app.trace.count('ocr') == 1


def test_map_cache_distinguishes_the_same_stage_in_two_events(app_factory):
    app = app_factory()
    runner = CampaignRun(app.config, app.device)
    assert runner.load_campaign('sp', folder='event_20240815_cn')
    assert runner.load_campaign('sp', folder=SELECTED)
    assert type(runner.campaign).__module__ == f'campaign.{SELECTED}.sp'
    assert not runner.load_campaign('sp', folder=SELECTED)


def test_sp_checks_the_selected_map_and_skips_when_its_file_is_missing(app_factory, monkeypatch):
    app = app_factory()
    app.config.override(Campaign_Event=CAPSULE, Campaign_Name='SP')
    path = f'./campaign/{SELECTED}/sp.py'
    isfile = os.path.isfile
    monkeypatch.setattr(os.path, 'isfile', lambda file: isfile(file) and str(file) != path)

    with pytest.raises(TaskEnd):
        app.event_sp()

    assert app.trace == ['ocr', path]
    assert app.config.Campaign_Event == SELECTED
    assert not app.config.Scheduler_Enable
    assert app.loaded == []


@pytest.mark.parametrize('command', ['event', 'event_a', 'event_sp'])
@pytest.mark.parametrize('folder, title', [
    (CAPSULE_DECEMBER, '完全不认识的活动'),
    (CAPSULE, '复刻响彻于天穹之音·上篇'),
])
def test_unavailable_title_keeps_the_task_enabled_and_never_loads_a_map(
        app_factory, monkeypatch, command, folder, title):
    app = app_factory(title)
    app.config.override(Campaign_Event=folder, Campaign_Name='SP', EventDaily_StageFilter='D3')
    monkeypatch.setattr(CampaignRun, 'load_campaign', lambda *args, **kwargs: pytest.fail('Loaded an unknown event'))

    with pytest.raises(RequestHumanTakeover):
        getattr(app, command)()

    assert app.config.Scheduler_Enable
    assert app.config.Campaign_Event == folder
    assert app.trace == ['ocr']
    assert app.loaded == []
