"""The fourth-place Fullhouse policy by Timo Janssen."""

from fullhouse_sixmax import FullhouseSixMax, load_finalist, native_evaluators


EQUITY_BACKEND = native_evaluators()
_POLICY = load_finalist('gunslinger')


class Agent(FullhouseSixMax):
    decide = staticmethod(_POLICY.decide)
