"""Weather forecasts for ATLAS (INT-05). ``fake`` is deterministic; ``live`` calls Open-Meteo."""

from .base import DailyWeather, WeatherProvider, daily_forecast
from .fake import FakeWeather
from .open_meteo import OpenMeteoWeather

__all__ = ["DailyWeather", "FakeWeather", "OpenMeteoWeather", "WeatherProvider", "daily_forecast"]
