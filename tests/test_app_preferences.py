import json

import pytest

from app_preferences import AppPreferences, TurnSummaryMode, load_preferences, save_preferences
from utils import user_data_path


def test_missing_preferences_do_not_create_file():
    assert load_preferences() == AppPreferences()
    assert not (user_data_path() / "preferences.json").exists()


@pytest.mark.parametrize("mode", list(TurnSummaryMode))
@pytest.mark.parametrize("autosave_enabled", [True, False])
def test_round_trip(mode, autosave_enabled):
    preferences = AppPreferences(mode, autosave_enabled)
    save_preferences(preferences)
    assert load_preferences() == preferences


def test_older_preferences_enable_autosave():
    (user_data_path() / "preferences.json").write_text('{"turn_summary_mode": "never"}', encoding="utf-8")
    assert load_preferences() == AppPreferences(TurnSummaryMode.NEVER, autosave_enabled=True)


@pytest.mark.parametrize(("payload", "expected"), [
    ('{"turn_summary_mode": "never", "autosave_enabled": "false"}', AppPreferences(TurnSummaryMode.NEVER)),
    ('{"turn_summary_mode": "bad", "autosave_enabled": false}', AppPreferences(autosave_enabled=False)),
])
def test_invalid_field_preserves_other_preference(payload, expected, caplog):
    (user_data_path() / "preferences.json").write_text(payload, encoding="utf-8")
    assert load_preferences() == expected
    assert "Could not load" in caplog.text


@pytest.mark.parametrize("payload", ['broken', '[]', '{"turn_summary_mode": "bad"}', '{"turn_summary_mode": null}'])
def test_invalid_preferences_use_default(payload, caplog):
    (user_data_path() / "preferences.json").write_text(payload)
    assert load_preferences() == AppPreferences()
    assert "Could not load" in caplog.text


def test_unreadable_preferences_use_default(caplog):
    (user_data_path() / "preferences.json").mkdir()
    assert load_preferences() == AppPreferences()
    assert "Could not load" in caplog.text


def test_failed_atomic_write_preserves_file(monkeypatch):
    save_preferences(AppPreferences(TurnSummaryMode.ALWAYS, autosave_enabled=False))
    def fail(*args):
        raise OSError("disk failure")
    monkeypatch.setattr("app_preferences.os.replace", fail)
    with pytest.raises(OSError):
        save_preferences(AppPreferences(TurnSummaryMode.NEVER))
    assert json.loads((user_data_path() / "preferences.json").read_text()) == {
        "turn_summary_mode": "always", "autosave_enabled": False,
    }
    assert not list(user_data_path().glob("*.tmp"))
