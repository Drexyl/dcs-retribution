from __future__ import annotations


class CommandError(Exception):
    """A command that was refused, with a message fit to show the user."""


class NotFoundError(CommandError):
    """The target doesn't exist, or the viewer isn't allowed to know that it does."""


class NotAllowedError(CommandError):
    pass


class InvalidCommandError(CommandError):
    pass


class StaleRevisionError(CommandError):
    """The target changed after the viewer last saw it."""


class BusyError(CommandError):
    """The game couldn't take the command in time. Nothing was changed."""
