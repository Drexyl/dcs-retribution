"""Looking at and changing settings by name, for any user interface."""

from __future__ import annotations

import json
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from html import unescape
from pathlib import Path
from typing import Any, TYPE_CHECKING

from .booleanoption import BooleanOption
from .boundedfloatoption import BoundedFloatOption
from .boundedintoption import BoundedIntOption
from .choicesoption import ChoicesOption
from .minutesoption import MinutesOption
from .optiondescription import OptionDescription
from .settings import Settings

if TYPE_CHECKING:
    from game.plugins.luaplugin import LuaPlugin, LuaPluginOption

Value = bool | int | float | str

DEFAULTS_NAME = "Default"

#: These aren't described in Settings, because the page that has them has more on it.
CHEATS = {
    "enable_frontline_cheats": "Move front lines",
    "enable_base_capture_cheat": "Capture bases",
    "enable_runway_state_cheat": "Damage and repair runways",
    "enable_transfer_cheat": "Move squadrons instantly",
    "enable_air_wing_adjustments": "Change the air wings during the campaign",
    "enable_enemy_buy_sell": "Manage OPFOR's purchases, transfers and stances",
}

_TAGS = re.compile(r"<br\s*/?>|</p>|</li>|</h\d>", re.IGNORECASE)
_LINKS = re.compile(r"<a [^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
_OTHER_TAGS = re.compile(r"<[^>]+>")


class SettingError(Exception):
    """The message says why a setting can't have that value."""


def plain_text(text: str | None) -> str | None:
    """Descriptions were written for Qt labels, which understand some HTML."""
    if text is None:
        return None
    text = _LINKS.sub(r"\2 (\1)", text)
    return unescape(_OTHER_TAGS.sub("", _TAGS.sub("\n", text))).strip()


@dataclass(frozen=True)
class SettingView:
    name: str
    label: str
    #: "boolean", "choice", "integer", "decimal" or "minutes".
    kind: str
    value: Value
    detail: str | None = None
    tooltip: str | None = None
    choices: tuple[str, ...] = ()
    min: float | None = None
    max: float | None = None
    step: float | None = None


@dataclass(frozen=True)
class SettingsSection:
    title: str
    settings: tuple[SettingView, ...]


@dataclass(frozen=True)
class SettingsPage:
    title: str
    sections: tuple[SettingsSection, ...]


@dataclass(frozen=True)
class PluginView:
    id: str
    name: str
    description: str
    enabled: bool
    options: tuple[SettingView, ...] = field(default=())


def _view(name: str, option: OptionDescription, value: Any) -> SettingView:
    kind: str
    shown: Value
    choices: tuple[str, ...] = ()
    low: float | None = None
    high: float | None = None
    step: float | None = None
    if isinstance(option, BooleanOption):
        kind, shown = "boolean", bool(value) is not option.invert
    elif isinstance(option, ChoicesOption):
        kind, choices = "choice", tuple(option.choices)
        shown = next((t for t, v in option.choices.items() if v == value), str(value))
    elif isinstance(option, BoundedFloatOption):
        kind, shown = "decimal", float(value)
        low, high, step = option.min, option.max, 1 / option.divisor
    elif isinstance(option, BoundedIntOption):
        kind, shown = "integer", int(value)
        low, high, step = option.min, option.max, 1
    elif isinstance(option, MinutesOption):
        kind, shown = "minutes", round(value.total_seconds() / 60)
        low, high, step = option.min, option.max, 1
    else:
        raise TypeError(f"Unhandled option type: {option}")
    return SettingView(
        name,
        plain_text(option.text) or name,
        kind,
        shown,
        plain_text(option.detail),
        plain_text(option.tooltip),
        choices,
        low,
        high,
        step,
    )


def pages_of(settings: Settings) -> list[SettingsPage]:
    return [
        SettingsPage(
            page,
            tuple(
                SettingsSection(
                    section,
                    tuple(
                        _view(name, option, settings.__dict__[name])
                        for name, option in Settings.fields(page, section)
                    ),
                )
                for section in Settings.sections(page)
            ),
        )
        for page in Settings.pages()
    ]


def cheats_of(settings: Settings) -> list[SettingView]:
    return [
        SettingView(name, label, "boolean", bool(getattr(settings, name)))
        for name, label in CHEATS.items()
    ]


def _described() -> Iterator[tuple[str, OptionDescription]]:
    for page in Settings.pages():
        for section in Settings.sections(page):
            yield from Settings.fields(page, section)


def _boolean(value: Value) -> bool:
    if not isinstance(value, bool):
        raise SettingError("That can only be on or off.")
    return value


def _number(value: Value, low: float, high: float) -> float:
    if isinstance(value, (bool, str)):
        raise SettingError("That must be a number.")
    # Also refuses "not a number", which compares false with everything.
    if not low <= value <= high:
        raise SettingError(f"That must be from {low} to {high}.")
    return value


def change_setting(settings: Settings, name: str, value: Value) -> None:
    if name in CHEATS:
        setattr(settings, name, _boolean(value))
        return
    option = dict(_described()).get(name)
    changed: Any
    if option is None:
        raise SettingError("There is no such setting.")
    if isinstance(option, BooleanOption):
        changed = _boolean(value) is not option.invert
    elif isinstance(option, ChoicesOption):
        if value not in option.choices:
            raise SettingError("That isn't one of the choices.")
        changed = option.choices[str(value)]
    elif isinstance(option, BoundedFloatOption):
        changed = _number(value, option.min, option.max)
    elif isinstance(option, BoundedIntOption):
        changed = int(_number(value, option.min, option.max))
    elif isinstance(option, MinutesOption):
        minutes = int(_number(value, option.min, option.max))
        changed = timedelta(minutes=minutes)
    else:
        raise TypeError(f"Unhandled option type: {option}")
    settings.__dict__[name] = changed


def _plugins() -> list[LuaPlugin]:
    from game.plugins import LuaPluginManager

    return LuaPluginManager.plugins()


def add_new_plugins(settings: Settings) -> None:
    """Gives plugins that the settings don't know about yet their defaults."""
    for plugin in _plugins():
        settings.initialize_plugin_option(plugin.identifier, plugin.value)
        for option in plugin.options:
            settings.initialize_plugin_option(option.identifier, option.value)


def _plugin_option_view(settings: Settings, option: LuaPluginOption) -> SettingView:
    value = settings.plugins.get(option.identifier, option.value)
    if isinstance(option.value, bool):
        return SettingView(option.identifier, option.name, "boolean", bool(value))
    if isinstance(option.value, str):
        return SettingView(
            option.identifier,
            option.name,
            "choice" if option.choices else "text",
            str(value),
            choices=tuple(option.choices or ()),
        )
    is_whole = isinstance(option.value, int)
    return SettingView(
        option.identifier,
        option.name,
        "integer" if is_whole else "decimal",
        value,
        min=option.min,
        max=option.max,
        step=1 if is_whole else 0.01,
    )


def plugins_of(settings: Settings) -> list[PluginView]:
    return [
        PluginView(
            plugin.identifier,
            plugin.name,
            plugin.description,
            bool(settings.plugins.get(plugin.identifier, plugin.value)),
            tuple(_plugin_option_view(settings, o) for o in plugin.options),
        )
        for plugin in _plugins()
        if plugin.show_in_ui
    ]


def change_plugin(settings: Settings, identifier: str, value: Value) -> None:
    """Turns a plugin on or off, or changes one of its options."""
    for plugin in _plugins():
        if plugin.identifier == identifier and plugin.show_in_ui:
            settings.set_plugin_option(identifier, _boolean(value))
            return
        for option in plugin.options:
            if option.identifier == identifier:
                settings.set_plugin_option(identifier, _option_value(option, value))
                return
    raise SettingError("There is no such plugin or option.")


def _option_value(option: LuaPluginOption, value: Value) -> Value:
    if isinstance(option.value, bool):
        return _boolean(value)
    if isinstance(option.value, str):
        if not isinstance(value, str) or (
            option.choices is not None and value not in option.choices
        ):
            raise SettingError("That isn't one of the choices.")
        return value
    number = _number(value, option.min, option.max)
    return int(number) if isinstance(option.value, int) else float(number)


def copy_into(settings: Settings, state: dict[str, Any]) -> None:
    """Replaces every setting.

    Settings.__setstate__ (which copying and unpickling use) would also make the
    plugins follow these settings, even if another campaign is open.
    """
    new_state = Settings().__dict__
    new_state.update(Settings.deserialize_state_dict(dict(state)))
    new_state["plugins"] = dict(new_state["plugins"])
    settings.__dict__.update(new_state)
    add_new_plugins(settings)


def copy_of(settings: Settings) -> Settings:
    copy = Settings()
    copy_into(copy, settings.__dict__)
    return copy


def list_files(folder: Path) -> list[str]:
    return sorted((p.stem for p in folder.glob("*.zip")), key=str.lower)


def save_to(path: Path, settings: Settings) -> None:
    text = json.dumps(settings.__dict__, indent=2, default=Settings.default_json)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{path.stem}.json", text)


def load_from(path: Path, settings: Settings) -> None:
    """Replaces every setting. Nothing changes if the file can't be used."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = [n for n in archive.namelist() if n.lower().endswith(".json")]
            wanted = f"{path.stem}.json".lower()
            # The file may have been renamed since.
            name = next((n for n in names if n.lower() == wanted), names[0])
            state = json.loads(
                archive.read(name).decode("utf-8"), object_hook=Settings.obj_hook
            )
        copy_into(settings, state)
    except FileNotFoundError as ex:
        raise SettingError("There is no such file.") from ex
    except Exception as ex:
        raise SettingError("That file doesn't hold usable settings.") from ex


def load_defaults(folder: Path, settings: Settings) -> None:
    """Loads the user's defaults, or makes these settings the defaults."""
    path = folder / f"{DEFAULTS_NAME}.zip"
    if path.exists():
        try:
            load_from(path, settings)
        except SettingError as ex:
            raise SettingError(
                f"The default settings can't be read. Replace or delete {path}."
            ) from ex
    else:
        save_to(path, settings)
        add_new_plugins(settings)
