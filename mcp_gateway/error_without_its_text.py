"""Gives a log line an error's kind and place without the error's own text."""

from types import TracebackType


class ErrorWithItsTextLeftOutError(Exception):
    """Stands in a log line for an error. Its text is the class of that error."""


def without_its_text(
    error: BaseException,
) -> tuple[type[BaseException], BaseException, TracebackType | None]:
    """Return what `exc_info` takes: the error's class and stack, and not its text."""
    # An error's own text may hold a server's reply, a key or a credential, and so
    # may the errors it was raised from. Its class and its stack hold only code.
    stand_in = ErrorWithItsTextLeftOutError(type(error).__name__)
    return (ErrorWithItsTextLeftOutError, stand_in, error.__traceback__)
