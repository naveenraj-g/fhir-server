from enum import Enum


class DeviceMetricCategory(str, Enum):
    """DeviceMetric.category (DeviceMetricCategory, required) - stored by value."""

    measurement = "measurement"
    setting = "setting"
    calculation = "calculation"
    unspecified = "unspecified"
