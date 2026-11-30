"""Application preferences, stored independently of campaigns."""
from dataclasses import dataclass
from enum import Enum
import json
import logging
import os
from pathlib import Path
import tempfile

from utils import user_data_path

logger = logging.getLogger(__name__)


class TurnSummaryMode(str, Enum):
    ALWAYS = "always"
    AUTOMATIC = "automatic"
    NEVER = "never"


@dataclass(frozen=True)
class AppPreferences:
    turn_summary_mode: TurnSummaryMode = TurnSummaryMode.AUTOMATIC
    autosave_enabled: bool = True


def load_preferences() -> AppPreferences:
    try:
        payload = json.loads((user_data_path() / "preferences.json").read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Preferences must be an object")
    except FileNotFoundError:
        return AppPreferences()
    except (OSError, ValueError, TypeError) as exc:
        logger.warning("Could not load application preferences: %s", exc)
        return AppPreferences()

    try:
        mode = TurnSummaryMode(payload.get("turn_summary_mode", TurnSummaryMode.AUTOMATIC))
    except (ValueError, TypeError) as exc:
        logger.warning("Could not load turn summary preference: %s", exc)
        mode = TurnSummaryMode.AUTOMATIC

    autosave_enabled = payload.get("autosave_enabled", True)
    if not isinstance(autosave_enabled, bool):
        logger.warning("Could not load autosave preference. Expected a boolean.")
        autosave_enabled = True
    return AppPreferences(mode, autosave_enabled)


def save_preferences(preferences: AppPreferences) -> None:
    """Publish atomically; propagate failures so the UI can retain its old choice."""
    if not isinstance(preferences.autosave_enabled, bool):
        raise ValueError("autosave_enabled must be a boolean")
    payload = json.dumps({
        "turn_summary_mode": TurnSummaryMode(preferences.turn_summary_mode).value,
        "autosave_enabled": preferences.autosave_enabled,
    }, indent=2)
    target = user_data_path() / "preferences.json"
    temporary = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                                         prefix=target.name + ".", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove temporary preferences file: %s", temporary)
