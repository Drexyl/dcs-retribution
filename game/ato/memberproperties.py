"""Checks aircraft properties, such as helmet or datalink settings."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from dcs.unitpropertydescription import UnitPropertyDescription

from game.dcs.aircrafttype import AircraftType
from game.radio.datalink import DataLinkKey

PropertyValue = bool | int | float | str

MAX_TEXT_LENGTH = 32


def is_editable(prop: UnitPropertyDescription) -> bool:
    """False for section titles, and for properties that DCS describes incompletely."""
    match prop.control:
        case "checkbox" | "editbox":
            return prop.default is not None
        case "comboList":
            return prop.default is not None and prop.values is not None
        case "slider" | "spinbox":
            return None not in (prop.default, prop.minimum, prop.maximum)
        case _:
            return False


def offered_values(
    aircraft: AircraftType, prop: UnitPropertyDescription, limit_to: date | None
) -> dict[Any, str]:
    """The choices for a list property, optionally only those of the period."""
    values = prop.values or {}
    if limit_to is None:
        return dict(values)
    allowed = aircraft.property_date_gate.available_value_ids(prop, limit_to)
    return {ident: values[ident] for ident in allowed}


def check_value(
    aircraft: AircraftType,
    prop: UnitPropertyDescription,
    value: Any,
    limit_to: date | None,
) -> PropertyValue | None:
    """Returns the value to store, or None to go back to the default.

    Raises ValueError, with a message for the user, if it isn't allowed.
    """
    if value is None:
        return None
    label = prop.label or prop.identifier
    match prop.control:
        case "checkbox":
            if not isinstance(value, bool):
                raise ValueError(f"{label} can only be on or off.")
            return value
        case "comboList":
            for ident in offered_values(aircraft, prop, limit_to):
                if ident == value and isinstance(ident, bool) == isinstance(
                    value, bool
                ):
                    return ident
            raise ValueError(f"That isn't one of the choices for {label}.")
        case "slider" | "spinbox":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{label} must be a number.")
            assert prop.minimum is not None and prop.maximum is not None
            if not prop.minimum <= value <= prop.maximum:
                raise ValueError(
                    f"{label} must be between {prop.minimum} and {prop.maximum}."
                )
            return int(value) if float(value).is_integer() else value
        case "editbox":
            if not isinstance(value, str):
                raise ValueError(f"{label} must be text.")
            return _check_text(aircraft, prop.identifier, label, value.strip()) or None
    raise ValueError(f"{label} can't be changed.")


def _check_text(aircraft: AircraftType, ident: str, label: str, value: str) -> str:
    if not value:
        return ""
    link = DataLinkKey.from_aircraft_type(aircraft)
    if link is not DataLinkKey.Unknown:
        value = value.upper()
    if link in (DataLinkKey.LINK16, DataLinkKey.SADL):
        if ident == link.value:
            digits = 5 if link is DataLinkKey.LINK16 else 4
            if not re.fullmatch(rf"[0-7]{{1,{digits}}}", value):
                raise ValueError(f"{label} is up to {digits} digits from 0 to 7.")
            return value.zfill(digits)
        if ident == "VoiceCallsignLabel" and not re.fullmatch("[A-Z]{1,2}", value):
            raise ValueError(f"{label} is up to two letters.")
        if ident == "VoiceCallsignNumber" and not re.fullmatch("[0-9]{1,2}", value):
            raise ValueError(f"{label} is up to two digits.")
    elif link is DataLinkKey.IDM:
        if ident == link.value:
            if not re.fullmatch("[A-Z0-9]|[12][A-Z0-9]|3[A-I0-9]", value):
                raise ValueError(f"{label} is a letter or digit, or 10 to 3I.")
        elif not re.fullmatch(r"[A-Z0-9/*\-+.]{1,5}", value):
            raise ValueError(f"{label} is up to five letters, digits or / * - + .")
    if len(value) > MAX_TEXT_LENGTH:
        raise ValueError(f"{label} is too long.")
    return value
