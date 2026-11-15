"""The published Fullhouse finalist policy from londrwus."""

from fullhouse_sixmax import FullhouseSixMax, load_finalist, native_evaluators


EQUITY_BACKEND = native_evaluators()
_POLICY = load_finalist('londrwus')


class Agent(FullhouseSixMax):
    decide = staticmethod(_POLICY.decide)
