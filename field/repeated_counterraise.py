"""Controlled opponent for repeated postflop raises with configurable bluffs."""

from random import Random

from _lib import act_raise, info
from balanced import Agent as Balanced


class Agent(Balanced):
    bluff = 0.16

    def on_table_start(self, info):
        super().on_table_start(info)
        self.counter = Random(724810 + info['seat'])

    def act(self, state):
        call, pot = state['to_call'], state['pot']
        if (state['street'] in ('flop', 'turn') and call and 'raise' in state['legal_actions']
                and state['folded'].count(False) == 2):
            _, _, draw, rank = info(state)
            category = rank >> 20
            board_ranks = {card[0] for card in state['board']}
            private_made = category >= 3 or (category == 2 and len(board_ranks) == len(state['board']))
            bluff_rate = self.bluff if draw else self.bluff / 4
            if private_made or self.counter.random() < bluff_rate:
                return act_raise(state, max(state['bets']) + 0.8 * (pot + call))
        return super().act(state)
