from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QVBoxLayout, QGridLayout

from game.timeofday import TimeOfDay
from game.weather.conditions import Conditions
from game.weather.forecast import Forecast
from qt_ui import uiconstants as CONST


class QWeatherWidget(QGroupBox):
    """
    UI Component to display current weather forecast
    """

    turn = None
    conditions = None

    def __init__(self):
        super(QWeatherWidget, self).__init__("")
        self.setProperty("style", "QWeatherWidget")

        self.icons = {
            TimeOfDay.Dawn: CONST.ICONS["Dawn"],
            TimeOfDay.Day: CONST.ICONS["Day"],
            TimeOfDay.Dusk: CONST.ICONS["Dusk"],
            TimeOfDay.Night: CONST.ICONS["Night"],
        }

        self.layout = QHBoxLayout()
        self.setLayout(self.layout)

        self.makeWeatherIcon()
        self.makeCloudRainFogWidget()
        self.makeWindsWidget()

    def makeWeatherIcon(self):
        """Makes the Weather Icon Widget"""
        self.weather_icon = QLabel()
        self.weather_icon.setPixmap(self.icons[TimeOfDay.Dawn])
        self.layout.addWidget(self.weather_icon)

    def makeCloudRainFogWidget(self):
        """Makes the Cloud, Rain, Fog Widget"""
        self.textLayout = QVBoxLayout()
        self.layout.addLayout(self.textLayout)

        self.forecastClouds = self.makeLabel()
        self.textLayout.addWidget(self.forecastClouds)

        self.forecastRain = self.makeLabel()
        self.textLayout.addWidget(self.forecastRain)

        self.forecastFog = self.makeLabel()
        self.textLayout.addWidget(self.forecastFog)

    def makeWindsWidget(self):
        """Factory for the winds widget."""
        windsLayout = QGridLayout()
        self.layout.addLayout(windsLayout)

        windsLayout.addWidget(self.makeIcon(CONST.ICONS["Weather_winds"]), 0, 0, 3, 1)

        windsLayout.addWidget(self.makeLabel("At GL"), 0, 1)
        windsLayout.addWidget(self.makeLabel("At FL08"), 1, 1)
        windsLayout.addWidget(self.makeLabel("At FL26"), 2, 1)

        self.windGLSpeedLabel = self.makeLabel("0kts")
        self.windGLDirLabel = self.makeLabel("0º")
        windsLayout.addWidget(self.windGLSpeedLabel, 0, 2)
        windsLayout.addWidget(self.windGLDirLabel, 0, 3)

        self.windFL08SpeedLabel = self.makeLabel("0kts")
        self.windFL08DirLabel = self.makeLabel("0º")
        windsLayout.addWidget(self.windFL08SpeedLabel, 1, 2)
        windsLayout.addWidget(self.windFL08DirLabel, 1, 3)

        self.windFL26SpeedLabel = self.makeLabel("0kts")
        self.windFL26DirLabel = self.makeLabel("0º")
        windsLayout.addWidget(self.windFL26SpeedLabel, 2, 2)
        windsLayout.addWidget(self.windFL26DirLabel, 2, 3)

    def makeLabel(self, text: str = "") -> QLabel:
        """Shorthand to generate a QLabel with widget standard style

        :arg pixmap QPixmap for the icon.
        """
        label = QLabel(text)
        label.setProperty("style", "text-sm")

        return label

    def makeIcon(self, pixmap: QPixmap) -> QLabel:
        """Shorthand to generate a QIcon with pixmap.

        :arg pixmap QPixmap for the icon.
        """
        icon = QLabel()
        icon.setPixmap(pixmap)

        return icon

    def setCurrentTurn(self, turn: int, conditions: Conditions) -> None:
        """Sets the turn information display.

        :arg turn Current turn number.
        :arg conditions Current time and weather conditions.
        """
        self.turn = turn
        self.conditions = conditions
        self.update_forecast()

    def update_forecast(self) -> None:
        """Shows the current conditions, which the conditions dialog can change."""
        forecast = Forecast.for_conditions(self.conditions)
        self.forecastClouds.setText(forecast.clouds)
        self.forecastRain.setText(forecast.rain)
        self.forecastFog.setText(forecast.fog)
        self.weather_icon.setPixmap(
            CONST.ICONS.get(f"Weather_{forecast.icon}")
            or CONST.ICONS["Weather_night-partly-cloudy"]
        )
        for wind, speed, direction in zip(
            forecast.winds,
            (self.windGLSpeedLabel, self.windFL08SpeedLabel, self.windFL26SpeedLabel),
            (self.windGLDirLabel, self.windFL08DirLabel, self.windFL26DirLabel),
        ):
            speed.setText(f"{wind.knots}kts")
            direction.setText(f"{wind.direction:03}º")
