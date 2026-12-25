"""Things that can go wrong, in words the window can show."""


class Problem(Exception):
    """str(problem) is what the person reads. `code` tells the engine what kind it is."""

    def __init__(self, message: str, code="problem"):
        super().__init__(message)
        self.code = code


class Stopped(Exception):
    """The person pressed Stop."""


def in_words(error: Exception) -> str:
    if isinstance(error, Problem):
        return str(error)
    if isinstance(error, OSError) and error.winerror == 112 or isinstance(error, OSError) and error.errno == 28:
        return "The drive is full, so nothing was changed. Make some room, then try again."
    if isinstance(error, PermissionError):
        return "Windows doesn’t let Dawn change a file there. Close the program if it’s open, then try again."
    return f"Something went wrong: {error or type(error).__name__}"
