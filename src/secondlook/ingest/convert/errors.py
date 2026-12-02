"""Conversion errors — messages must never echo document content."""


class ConvertError(Exception):
    """Raised when conversion cannot complete (limits, unsupported type, corrupt input)."""

    def __init__(self, message: str) -> None:
        if len(message) > 200:
            message = message[:197] + "..."
        super().__init__(message)
