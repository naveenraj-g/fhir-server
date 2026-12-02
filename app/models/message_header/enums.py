from enum import Enum


class MessageHeaderResponseCode(str, Enum):
    """MessageHeader.response.code (ResponseType, required) - stored by value."""

    ok = "ok"
    transient_error = "transient-error"
    fatal_error = "fatal-error"
