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
SELECTED = 'event_20250814_cn'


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

        def observe(original):
            def call(path):
                if str(path) in (f'./campaign/{CAPSULE}', f'./campaign/{SELECTED}') or str(path).endswith('/sp.py'):
                    app.trace.append(str(path))
                return original(path)
            return call

        monkeypatch.setattr(os, 'listdir', observe(os.listdir))
        monkeypatch.setattr(os.path, 'exists', observe(os.path.exists))
        monkeypatch.setattr(os.path, 'isfile', observe(os.path.isfile))
        return app
    return create


@pytest.mark.parametrize('command, name', [('event_a', 'ht6'), ('event_sp', 'sp')])
@pytest.mark.parametrize('folder', [CAPSULE, SELECTED])
def test_daily_and_sp_inspect_the_selected_directory_after_recognition(app_factory, monkeypatch, command, name, folder):
    app = app_factory(page=page_sp)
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
    assert type(campaign).__module__ == f'campaign.{SELECTED}.{name}'
    paths = [entry for entry in app.trace if entry != 'ocr']
    assert paths and all(CAPSULE not in path for path in paths)
    if folder == CAPSULE:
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
def test_event_resolves_localized_rerun_titles_before_converting_d3(app_factory, server, title):
    app = app_factory(title)
    app.config.override(SERVER=server, Campaign_Event=CAPSULE, Campaign_Name='D3')

    with pytest.raises(TaskEnd):
        app.event()

    campaign, = app.loaded
    assert type(campaign).__module__ == f'campaign.{SELECTED}.ht6'
    assert app.trace.count('ocr') == 1
    assert not campaign.config.MAP_EVENT_USE_SP_ENTRANCE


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
def test_unknown_title_keeps_the_task_enabled_and_never_loads_a_map(app_factory, monkeypatch, command):
    app = app_factory('完全不认识的活动')
    app.config.override(Campaign_Event=CAPSULE, Campaign_Name='SP', EventDaily_StageFilter='D3')
    monkeypatch.setattr(CampaignRun, 'load_campaign', lambda *args, **kwargs: pytest.fail('Loaded an unknown event'))

    with pytest.raises(RequestHumanTakeover):
        getattr(app, command)()

    assert app.config.Scheduler_Enable
    assert app.config.Campaign_Event == CAPSULE
    assert app.loaded == []
