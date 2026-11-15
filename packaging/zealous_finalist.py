"""ZealousEar's original Fullhouse finals entry and field priors."""

from fullhouse_sixmax import FullhouseSixMax, load_finalist, native_evaluators


EQUITY_BACKEND = native_evaluators(use_numpy=True)
_POLICY = load_finalist('zealousear')
from src.bot import _MODULES_OK
from src.opponent_model import _FIELD_PRIORS

if not _MODULES_OK or _FIELD_PRIORS is None:
    raise RuntimeError('ZealousEar did not load the shipped decision code and field priors')


class Agent(FullhouseSixMax):
    decide = staticmethod(_POLICY.decide)
