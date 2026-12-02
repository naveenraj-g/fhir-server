from enum import Enum


class LibraryStatus(str, Enum):
    """Library.status (PublicationStatus, required) - stored by value."""

    draft = "draft"
    active = "active"
    retired = "retired"
    unknown = "unknown"
