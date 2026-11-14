"""Stress river defense with heads-up overbets and occasional blocker bluffs."""

from _lib import CARDS, act_raise, card_bits, hand_rank
from balanced import Agent as Balanced


class Agent(Balanced):
    def act(self, state):
        if (state['street'] != 'river' or state['to_call'] or state['folded'].count(False) != 2
                or 'raise' not in state['legal_actions']):
            return super().act(state)

        seat, stacks, bets = state['seat'], state['stacks'], state['bets']
        opponent = next(i for i, folded in enumerate(state['folded']) if i != seat and not folded)
        behind = min(stacks[seat], stacks[opponent])
        if behind < state['pot']:
            return super().act(state)

        hole = [CARDS[card] for card in state['hole_cards']]
        board = [CARDS[card] for card in state['board']]
        public = card_bits(board)
        public_rank = hand_rank(public)
        rank = hand_rank(public | card_bits(hole))
        category = rank >> 20
        value = category >= 4 and rank > public_rank
        board_suits = [card // 13 for card in board]
        ace_blocker = any(card % 13 == 12 and board_suits.count(card // 13) == 3 for card in hole)
        bluff = (category <= 1 and category == public_rank >> 20 and ace_blocker
                 and self.random.random() < 0.45)
        if value or bluff:
            return act_raise(state, bets[seat] + min(behind, round(1.35 * state['pot'])))
        return super().act(state)
