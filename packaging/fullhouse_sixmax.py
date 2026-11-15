"""Adapt unmodified Fullhouse finalists to the Imperial six-seat table."""

from importlib.metadata import version
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from fullhouse_adapter import FullhouseOpponent


SOURCE_ROOT = Path(__file__).with_name('finalist_sources')
CHIP_FIELDS = ('pot', 'amount_owed', 'current_bet', 'your_stack', 'your_bet_this_street',
               'min_raise_to', 'max_raise_to', 'big_blind', 'small_blind')


def load_finalist(name):
    entry = SOURCE_ROOT / name / 'bot.py'
    spec = spec_from_file_location(f'finalist_{name}', entry)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def native_evaluators(use_numpy=False):
    import eval7

    royal = eval7.evaluate([eval7.Card(rank + 's') for rank in 'TJQKA'])
    if eval7.handtype(royal) != 'Straight Flush':
        raise RuntimeError('Native eval7 failed the evaluator check')
    evaluator = f'eval7 {version("eval7")}'
    if use_numpy:
        import numpy

        evaluator += f', numpy {numpy.__version__}'
    return evaluator


class FullhouseSixMax(FullhouseOpponent):
    """Keep the original 50/100 chip units and six seat positions."""

    include_blinds = False

    def on_table_start(self, info):
        super().on_table_start(info)
        self.scale, remainder = divmod(100, info['big_blind'])
        if remainder or self.scale < 1 or info['small_blind'] * self.scale != 50:
            raise ValueError('Fullhouse finalists need a 1:2 blind ratio in their original chip units')
        if info['num_players'] != 6:
            raise ValueError('Fullhouse finalists in this lineup need six seats')
        self.decide({'type': 'warmup'})

    def fullhouse_action(self, view):
        scale = self.scale
        for field in CHIP_FIELDS:
            view[field] *= scale
        for player in view['players']:
            player['stack'] *= scale
            player['bet_this_street'] *= scale
        for key in ('action_log', 'match_action_log'):
            view[key] = [{**event, 'amount': event['amount'] * scale} for event in view[key]]
        decision = self.decide(view)
        if decision.get('action') == 'raise':
            return {**decision, 'amount': (int(decision['amount']) + scale // 2) // scale}
        return decision
