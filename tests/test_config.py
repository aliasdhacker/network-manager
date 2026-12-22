import importlib

import config


def _load(monkeypatch, **env):
    for name in ('HOST', 'NETMANAGER_DEBUG'):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return importlib.reload(config).Config


def test_defaults_are_local_only_without_debugger(monkeypatch):
    cfg = _load(monkeypatch)
    assert cfg.HOST == '127.0.0.1'
    assert cfg.DEBUG_SERVER is False


def test_lan_and_debug_are_opt_in(monkeypatch):
    cfg = _load(monkeypatch, HOST='0.0.0.0', NETMANAGER_DEBUG='1')
    assert cfg.HOST == '0.0.0.0'
    assert cfg.DEBUG_SERVER is True
