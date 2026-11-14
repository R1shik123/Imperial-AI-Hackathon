"""Trap out of position with private made hands and selected draws."""

from _lib import CARDS, act_raise, info
from balanced import Agent as Balanced


class Agent(Balanced):
    def act(self, state):
        street = state['street']
        if (street not in ('flop', 'turn') or state['folded'].count(False) != 2
                or 'raise' not in state['legal_actions']):
            return super().act(state)

        seat, button, n = state['seat'], state['button'], len(state['stacks'])
        other = next(i for i, folded in enumerate(state['folded']) if i != seat and not folded)
        if (seat - button - 1) % n > (other - button - 1) % n:
            return super().act(state)

        _, strength, draw, _ = info(state)
        board_ranks = [CARDS[card] % 13 for card in state['board']]
        private_rank = any(CARDS[card] % 13 in board_ranks for card in state['hole_cards'])
        strong = strength >= 4 or strength >= 2 and (len(set(board_ranks)) == len(board_ranks) or private_rank)
        if not state['to_call'] and (strong or draw):
            return {'action': 'check'}
        if state['raises_this_street'] == 1:
            checked = any(event['seat'] == seat and event['street'] == street and event['action'] == 'check'
                          for event in state['history'])
            if checked and (strong or draw and self.random.random() < 0.30):
                return act_raise(state, max(state['bets']) + 0.8 * (state['pot'] + state['to_call']))
        return super().act(state)
