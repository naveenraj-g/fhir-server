from enum import Enum


class AdverseEventActuality(str, Enum):
    """AdverseEvent.actuality (AdverseEventActuality, required) - stored by value."""

    actual = "actual"
    potential = "potential"
