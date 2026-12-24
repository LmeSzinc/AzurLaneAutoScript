import pytest


@pytest.fixture
def updater(monkeypatch):
    # The WebUI process replaces PIL at import time. Keep real Pillow for the screenshot tests.
    monkeypatch.setattr('module.webui.fake_pil_module.import_fake_pil_module', lambda: None)
    from module.webui.updater import Updater

    monkeypatch.setattr(Updater, 'git', 'git')
    return Updater.__new__(Updater)


def test_empty_git_log(updater, monkeypatch):
    monkeypatch.setattr(updater, 'execute_output', lambda command: '')

    assert updater.get_commit() == (None, None, None, None)
    assert updater.get_commit('origin/master', n=20, short_sha1=True) == []


def test_commit_history(updater, monkeypatch):
    log = 'abc---Alice---today---first\ndef---Bob---yesterday---second'
    monkeypatch.setattr(updater, 'execute_output', lambda command: log)

    assert updater.get_commit(n=20) == [
        ('abc', 'Alice', 'today', 'first'),
        ('def', 'Bob', 'yesterday', 'second'),
    ]
