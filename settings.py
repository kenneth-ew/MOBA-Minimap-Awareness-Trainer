# Copyright (c) 2022 Eyeware Tech SA. All rights reserved.
#
# Licensed under the MIT License. See LICENSE file for license information.

# Built-in libraries
import json
import math
import os
import re
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

# Ranges accepted for each setting, shared with the user interface
MINIMAP_SIZE_RATIO_RANGE: Tuple[float, float] = (0.01, 1.0)
ALARM_TIMEOUT_SECONDS_RANGE: Tuple[float, float] = (0.5, 60.0)
GAZE_TOLERANCE_PERCENT_RANGE: Tuple[float, float] = (0.0, 100.0)
VOLUME_PERCENT_RANGE: Tuple[int, int] = (0, 99)

Region = Tuple[int, int, int, int]  # x, y, width, height in pixels of the minimap setup overlay


class Settings(NamedTuple):
    """
    User settings. The values below are the defaults, used for any setting the file does not provide
    """
    # Size of the default minimap box, used while the user has not drawn one
    minimap_size_as_screen_width_ratio: float = 0.15
    minimap_region: Optional[Region] = None
    alarm_timeout_seconds: float = 3.0
    visual_alarm_enabled: bool = True
    gaze_tolerance_percent: float = 10.0
    volume_percent: int = 50
    # Description of the audio output device. Empty means the system's default device
    audio_output: str = ""


def _number(value_range: Tuple[float, float], integer: bool = False) -> Callable[[Any], float]:
    minimum, maximum = value_range

    def parse(value: Any) -> float:
        # bool is a subclass of int in Python, so it is excluded explicitly
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("must be a number")
        # Out of range values are clamped rather than discarded, to keep as much of the user's intent as possible
        value = min(max(value, minimum), maximum)
        return int(round(value)) if integer else float(value)

    return parse


def _boolean(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("must be true or false")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("must be a text in double quotes")
    return value


def _region(value: Any) -> Optional[Region]:
    if value is None:
        return None
    if (
        not isinstance(value, list)
        or len(value) != 4
        or any(isinstance(item, bool) or not isinstance(item, int) for item in value)
        or value[2] <= 0
        or value[3] <= 0
    ):
        raise ValueError("must be null or [x, y, width, height] in whole pixels, with a positive size")
    return tuple(value)


_PARSERS: Dict[str, Callable[[Any], Any]] = {
    "minimap_size_as_screen_width_ratio": _number(MINIMAP_SIZE_RATIO_RANGE),
    "minimap_region": _region,
    "alarm_timeout_seconds": _number(ALARM_TIMEOUT_SECONDS_RANGE),
    "visual_alarm_enabled": _boolean,
    "gaze_tolerance_percent": _number(GAZE_TOLERANCE_PERCENT_RANGE),
    "volume_percent": _number(VOLUME_PERCENT_RANGE, integer=True),
    "audio_output": _text,
}
assert list(_PARSERS) == list(Settings._fields), "Every setting needs a parser"

# One `"key": value` pair per line, as save_settings writes them
_SETTING_LINE = re.compile(r'^\s*"([^"\\]+)"\s*:\s*(.+?)[\s,]*$')
# Stands for a value that is not valid JSON: every parser rejects it, which reports the setting as reset
_UNREADABLE = object()


def _read_values(text: str, problems: List[str]) -> Dict[str, Any]:
    """
    Parses the file, or when it is not valid JSON, every line that holds a setting
    """
    try:
        values = json.loads(text)
    except ValueError:
        problems.append("The file is not valid JSON: only the settings on readable lines were kept.")
    else:
        if isinstance(values, dict):
            return values
        problems.append("The file does not hold a JSON object: all settings were reset.")
        return {}

    values = {}
    for line in text.splitlines():
        match = _SETTING_LINE.match(line)
        if match:
            try:
                values[match.group(1)] = json.loads(match.group(2))
            except ValueError:
                values[match.group(1)] = _UNREADABLE
    return values


def load_settings(path: str) -> Tuple[Settings, List[str]]:
    """
    Reads the settings file, keeping every valid setting and using the default for the others.

    Returns the settings and a description of each problem found. A missing file is not a problem: it
    means the app has not saved any setting yet.
    """
    problems: List[str] = []
    try:
        with open(path, encoding="utf-8") as settings_file:
            text = settings_file.read()
    except FileNotFoundError:
        return Settings(), problems
    except (OSError, UnicodeDecodeError) as error:
        problems.append("The file could not be read ({}): all settings were reset.".format(error))
        return Settings(), problems

    values = _read_values(text, problems)
    settings = {}
    for name, parse in _PARSERS.items():
        if name not in values:
            continue
        try:
            settings[name] = parse(values.pop(name))
        except ValueError as error:
            problems.append("'{}' {}: reset to {}.".format(name, error, json.dumps(Settings._field_defaults[name])))
    for name in values:
        problems.append("'{}' is not a setting: removed.".format(name))
    return Settings(**settings), problems


def save_settings(path: str, settings: Settings) -> None:
    """
    Writes the settings, one per line. Raises OSError if the file cannot be written.
    """
    lines = ["    {}: {}".format(json.dumps(name), json.dumps(value)) for name, value in settings._asdict().items()]
    text = "{\n" + ",\n".join(lines) + "\n}\n"
    # Writing to a temporary file first means a crash cannot leave a half-written settings file
    temporary_path = path + ".tmp"
    with open(temporary_path, "w", encoding="utf-8") as settings_file:
        settings_file.write(text)
    os.replace(temporary_path, path)
