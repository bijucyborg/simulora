"""Reading business systems and turning what they hold into scenarios."""


class DataProblem(ValueError):
    """Something the user can put right. Safe to show: never contains a password or a raw error."""
