from PySide6 import QtCharts
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QGridLayout

from game import Game
from game.intel.knowledge import knows_strength
from game.theater import Player
from game.viewer import ADMIN_VIEWER


class QArmorChart(QFrame):
    def __init__(self, game: Game):
        super(QArmorChart, self).__init__()
        self.game = game
        self.initUi()

    def initUi(self):
        self.layout = QGridLayout()
        self.generateUnitCharts()
        self.setLayout(self.layout)

    def generateUnitCharts(self):
        self.alliedArmor = [
            d.allied_units.vehicles_count for d in self.game.game_stats.data_per_turn
        ]
        self.enemyArmor = [
            d.enemy_units.vehicles_count for d in self.game.game_stats.data_per_turn
        ]

        self.alliedArmorSerie = QtCharts.QLineSeries()
        self.alliedArmorSerie.setName("Allied vehicle count")
        for a, i in enumerate(self.alliedArmor):
            self.alliedArmorSerie.append(QPoint(a, i))

        self.enemyArmorSerie = QtCharts.QLineSeries()
        self.enemyArmorSerie.setColor(Qt.GlobalColor.red)
        self.enemyArmorSerie.setName("Enemy vehicle count")
        for a, i in enumerate(self.enemyArmor):
            self.enemyArmorSerie.append(QPoint(a, i))

        side = ADMIN_VIEWER.intel_side
        show_all = knows_strength(self.game, side)
        show_allied = show_all or side is Player.BLUE
        show_enemy = show_all or side is Player.RED
        self.chart = QtCharts.QChart()
        if show_allied:
            self.chart.addSeries(self.alliedArmorSerie)
        if show_enemy:
            self.chart.addSeries(self.enemyArmorSerie)
        self.chart.setTitle("Combat vehicles over time")

        self.chart.createDefaultAxes()
        self.chart.axisX().setTitleText("Turn")
        self.chart.axisX().setLabelFormat("%i")
        self.chart.axisX().setRange(0, len(self.alliedArmor))
        self.chart.axisX().applyNiceNumbers()

        self.chart.axisY().setLabelFormat("%i")
        self.chart.axisY().setRange(
            0,
            max(
                (self.alliedArmor if show_allied else [])
                + (self.enemyArmor if show_enemy else [])
            )
            + 10,
        )
        self.chart.axisY().applyNiceNumbers()

        self.chartView = QtCharts.QChartView(self.chart)
        self.chartView.setRenderHint(QPainter.RenderHint.Antialiasing)

        self.layout.addWidget(self.chartView, 0, 0)
