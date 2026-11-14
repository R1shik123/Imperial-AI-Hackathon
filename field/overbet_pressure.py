"""Controlled postflop stress opponent for very large opening shoves."""

from random import Random

from _lib import info
from balanced import Agent as Balanced


class Pressure(Balanced):
    bluff_rate = 0.08

    def on_table_start(self, info):
        super().on_table_start(info)
        self.pressure = Random(65019 + info['seat'])

    def act(self, state):
        seat = state['seat']
        stack = state['stacks'][seat]
        if (state['street'] in ('flop', 'turn') and 'raise' in state['legal_actions']
                and state['to_call'] == 0 and stack >= 2 * state['pot']
                and state['folded'].count(False) == 2):
            board = state['board']
            _, _, draw, rank = info(state)
            category = rank >> 20
            private_two_pair = category == 2 and len({card[0] for card in board}) == len(board)
            air = category < 2 and self.pressure.random() < self.bluff_rate / 4
            if category >= 3 or private_two_pair or air or (draw and self.pressure.random() < self.bluff_rate):
                return {'action': 'raise', 'amount': state['max_raise_to']}
        return super().act(state)


Agent = Pressure
