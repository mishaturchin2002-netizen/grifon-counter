"""Reference session balance. Preserve the arithmetic and report unreliable intervals."""

from dataclasses import dataclass


@dataclass
class Occupancy:
    initial: int | None
    entered: int = 0
    exited: int = 0
    interrupted: bool = False
    deficit_seen: bool = False
    offset: int | None = None

    def __post_init__(self):
        if self.initial is not None and (type(self.initial) is not int or self.initial < 0):
            raise ValueError("Initial occupancy must be unknown or a nonnegative integer")

    def correct(self, actual):
        if type(actual) is not int or actual < 0:
            raise ValueError("Corrected occupancy must be a nonnegative integer")
        self.offset = actual - self.entered + self.exited
        self.interrupted = False
        self.deficit_seen = False

    def record(self, direction):
        if direction == "in":
            self.entered += 1
        elif direction == "out":
            self.exited += 1
        else:
            raise ValueError("Direction must be in or out")
        if self.raw is not None and self.raw < 0:
            self.deficit_seen = True

    @property
    def raw(self):
        base = self.offset if self.offset is not None else self.initial
        return None if base is None else base + self.entered - self.exited

    @property
    def estimated(self):
        if self.interrupted or self.deficit_seen:
            return None
        return self.raw
