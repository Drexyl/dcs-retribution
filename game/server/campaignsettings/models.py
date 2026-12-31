from __future__ import annotations

from pydantic import BaseModel

from game.settings import Settings
from game.settings.editing import (
    PluginView,
    SettingView,
    cheats_of,
    pages_of,
    plugins_of,
)

# Pydantic picks the member with the value's own type, so true doesn't become 1.
SettingValue = bool | int | float | str


class SettingJs(BaseModel):
    id: str
    label: str
    #: "boolean", "choice", "integer", "decimal", "minutes" or "text".
    kind: str
    value: SettingValue
    detail: str | None
    tooltip: str | None
    choices: list[str]
    min: float | None
    max: float | None
    step: float | None

    class Config:
        title = "Setting"

    @staticmethod
    def of(view: SettingView) -> SettingJs:
        return SettingJs(
            id=view.name,
            label=view.label,
            kind=view.kind,
            value=view.value,
            detail=view.detail,
            tooltip=view.tooltip,
            choices=list(view.choices),
            min=view.min,
            max=view.max,
            step=view.step,
        )


class SettingsSectionJs(BaseModel):
    title: str
    settings: list[SettingJs]

    class Config:
        title = "SettingsSection"


class SettingsPageJs(BaseModel):
    title: str
    sections: list[SettingsSectionJs]

    class Config:
        title = "SettingsPage"


class PluginJs(BaseModel):
    id: str
    name: str
    description: str
    enabled: bool
    options: list[SettingJs]

    class Config:
        title = "Plugin"

    @staticmethod
    def of(plugin: PluginView) -> PluginJs:
        return PluginJs(
            id=plugin.id,
            name=plugin.name,
            description=plugin.description,
            enabled=plugin.enabled,
            options=[SettingJs.of(o) for o in plugin.options],
        )


class CampaignSettingsJs(BaseModel):
    pages: list[SettingsPageJs]
    cheats: list[SettingJs]
    plugins: list[PluginJs]

    class Config:
        title = "CampaignSettings"

    @staticmethod
    def of(settings: Settings) -> CampaignSettingsJs:
        return CampaignSettingsJs(
            pages=[
                SettingsPageJs(
                    title=page.title,
                    sections=[
                        SettingsSectionJs(
                            title=section.title,
                            settings=[SettingJs.of(s) for s in section.settings],
                        )
                        for section in page.sections
                    ],
                )
                for page in pages_of(settings)
            ],
            cheats=[SettingJs.of(s) for s in cheats_of(settings)],
            plugins=[PluginJs.of(p) for p in plugins_of(settings)],
        )


class ChangeSettingRequest(BaseModel):
    id: str
    value: SettingValue
    #: True if it is a plugin or one of its options.
    plugin: bool = False
