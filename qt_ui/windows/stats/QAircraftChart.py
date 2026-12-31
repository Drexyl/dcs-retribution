from PySide6 import QtCharts
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QGridLayout

from game import Game
from game.intel.knowledge import knows_strength
from game.theater import Player
from game.viewer import ADMIN_VIEWER


class QAircraftChart(QFrame):
    def __init__(self, game: Game):
        super(QAircraftChart, self).__init__()
        self.game = game
        self.initUi()

    def initUi(self):
        self.layout = QGridLayout()
        self.generateUnitCharts()
        self.setLayout(self.layout)

    def generateUnitCharts(self):
        self.alliedAircraft = [
            d.allied_units.aircraft_count for d in self.game.game_stats.data_per_turn
        ]
        self.enemyAircraft = [
            d.enemy_units.aircraft_count for d in self.game.game_stats.data_per_turn
        ]

        self.alliedAircraftSerie = QtCharts.QLineSeries()
        self.alliedAircraftSerie.setName("Allied aircraft count")
        for a, i in enumerate(self.alliedAircraft):
            self.alliedAircraftSerie.append(QPoint(a, i))

        self.enemyAircraftSerie = QtCharts.QLineSeries()
        self.enemyAircraftSerie.setColor(Qt.GlobalColor.red)
        self.enemyAircraftSerie.setName("Enemy aircraft count")
        for a, i in enumerate(self.enemyAircraft):
            self.enemyAircraftSerie.append(QPoint(a, i))

        side = ADMIN_VIEWER.intel_side
        show_all = knows_strength(self.game, side)
        show_allied = show_all or side is Player.BLUE
        show_enemy = show_all or side is Player.RED
        self.chart = QtCharts.QChart()
        if show_allied:
            self.chart.addSeries(self.alliedAircraftSerie)
        if show_enemy:
            self.chart.addSeries(self.enemyAircraftSerie)
        self.chart.setTitle("Aircraft forces over time")

        self.chart.createDefaultAxes()
        self.chart.axisX().setTitleText("Turn")
        self.chart.axisX().setLabelFormat("%i")
        self.chart.axisX().setRange(0, len(self.alliedAircraft))
        self.chart.axisX().applyNiceNumbers()

        self.chart.axisY().setLabelFormat("%i")
        self.chart.axisY().setRange(
            0,
            max(
                (self.alliedAircraft if show_allied else [])
                + (self.enemyAircraft if show_enemy else [])
            )
            + 10,
        )
        self.chart.axisY().applyNiceNumbers()

        self.chartView = QtCharts.QChartView(self.chart)
        self.chartView.setRenderHint(QPainter.RenderHint.Antialiasing)

        self.layout.addWidget(self.chartView, 0, 0)
