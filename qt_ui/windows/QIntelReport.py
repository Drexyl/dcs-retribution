from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QScrollArea, QVBoxLayout, QWidget

from game import Game
from game.intel.knowledge import knowledge_of
from game.theater import ControlPoint, TheaterGroundObject
from game.viewer import ADMIN_VIEWER

HIDDEN_BY_FOG = (
    "Hidden by fog of war. The map layers panel can show everything instead."
)


class QIntelReport(QDialog):
    """Shows what is known about something of the enemy's. Nothing can be changed."""

    def __init__(self, parent: QWidget, title: str, lines: list[str]) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(title)
        self.setMinimumSize(350, 300)
        text = QLabel("<br>".join(lines))
        text.setTextFormat(Qt.TextFormat.RichText)
        text.setAlignment(Qt.AlignmentFlag.AlignTop)
        text.setWordWrap(True)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(text)
        layout = QVBoxLayout()
        layout.addWidget(scroll)
        self.setLayout(layout)


class QSiteReport(QIntelReport):
    def __init__(self, parent: QWidget, game: Game, tgo: TheaterGroundObject) -> None:
        side = ADMIN_VIEWER.intel_side
        known = None if side is None else knowledge_of(game.coalition_for(side), tgo)
        if known is None:
            super().__init__(parent, "Intelligence", ["Nothing is known."])
            return
        lines = [f"<b>{escape(known.name)}</b>", escape(known.summary), ""]
        for unit in known.units:
            name = escape(unit.name)
            lines.append(name if unit.alive else f"<s>{name}</s> destroyed")
        if not known.units:
            lines.append("What is there isn't known.")
        super().__init__(parent, "Intelligence", lines)


class QBaseReport(QIntelReport):
    def __init__(self, parent: QWidget, game: Game, cp: ControlPoint) -> None:
        side = ADMIN_VIEWER.intel_side
        if cp.is_fleet and side is not None:
            known = knowledge_of(game.coalition_for(side), cp.find_main_tgo())
            if known is None or not known.is_identified:
                lines = ["What is there isn't known."]
                super().__init__(parent, "Intelligence", lines)
                return
        report = (
            None if side is None else game.coalition_for(side).intel.bases.get(cp.id)
        )
        lines = [f"<b>{escape(cp.name)}</b>"]
        if report is None:
            lines.append("What is based here isn't known.")
        else:
            lines.append(f"Seen on turn {report.turn} ({report.source.value})")
            for title, counts in (
                ("Aircraft", report.aircraft),
                ("Vehicles", report.vehicles),
            ):
                lines += ["", f"<b>{title}</b>"]
                lines += [f"{count} x {escape(name)}" for name, count in counts]
                if not counts:
                    lines.append("None")
        super().__init__(parent, "Intelligence", lines)
