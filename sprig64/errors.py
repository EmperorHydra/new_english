class Fault(Exception):
    """A structured diagnostic. Positions are added from the innermost site out."""

    def __init__(self, code, message, **where):
        super().__init__(message)
        self.detail = {"code": code, "message": message, **where}

    def at(self, **where):
        for key, value in where.items():
            if value is not None:
                self.detail.setdefault(key, value)
        return self
