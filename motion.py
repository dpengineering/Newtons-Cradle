from dataclasses import dataclass, field
from typing import Callable, NamedTuple

from dpeaDPi import StepperDriver

from config import MOTION_TIMEOUT_S


class Axis(NamedTuple):
    board: StepperDriver
    stepper: int
    name: str


@dataclass(frozen=True)
class MoveTo:
    axis: Axis
    target: int

    def start(self, now):
        self.axis.board.moveToAbsolutePositionInSteps(self.axis.stepper, self.target, False)

    def done(self, now):
        # The position check keeps a status read that lands before the board starts moving from counting as done.
        board, stepper, _ = self.axis
        return board.getStepperStatus(stepper).stopped and board.getCurrentPositionInSteps(stepper) == self.target


class StartMove(MoveTo):
    """Sends the move without waiting for it. An AwaitMove later in the plan waits for it."""

    def done(self, now):
        return True


class AwaitMove(MoveTo):
    def start(self, now):
        pass


@dataclass
class Settle:
    seconds: float
    _until: float = field(default=0.0, init=False)

    def start(self, now):
        self._until = now + self.seconds

    def done(self, now):
        return now >= self._until


@dataclass(frozen=True)
class Do:
    action: Callable[[], None]

    def start(self, now):
        self.action()

    def done(self, now):
        return True


class Step:
    def __init__(self, *parts):
        self.parts = parts


class MotionRunner:
    """Runs a plan one Step at a time without blocking.

    Each Step is a state whose moves are sent on entry. tick() polls the parts
    still running and enters the next Step once they are all done.
    """

    def __init__(self, clock):
        self._clock = clock
        self._steps = []
        self._pending = []
        self._deadline = 0.0

    @property
    def busy(self):
        return bool(self._pending or self._steps)

    def start(self, plan):
        self._steps = list(plan)
        self._pending = []
        self.tick()

    def clear(self):
        self._steps = []
        self._pending = []

    def tick(self):
        while True:
            now = self._clock()
            self._pending = [part for part in self._pending if not part.done(now)]
            if self._pending:
                if now > self._deadline:
                    raise TimeoutError("motion did not finish within %.0fs" % MOTION_TIMEOUT_S)
                return
            if not self._steps:
                return
            step = self._steps.pop(0)
            self._deadline = now + MOTION_TIMEOUT_S
            for part in step.parts:
                part.start(now)
            self._pending = list(step.parts)
