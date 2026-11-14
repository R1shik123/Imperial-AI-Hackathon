"""Continue heads-up aggression on the turn and river with value and bluffs."""

from _lib import act_raise, info
from balanced import Agent as Balanced


class Agent(Balanced):
    def act(self, state):
        street = state['street']
        if (street not in ('turn', 'river') or state['to_call'] or state['folded'].count(False) != 2
                or 'raise' not in state['legal_actions']):
            return super().act(state)

        seat = state['seat']
        previous = 'flop' if street == 'turn' else 'turn'
        last_raiser = next((event['seat'] for event in reversed(state['history'])
                            if event['street'] == previous and event['action'] == 'raise'), None)
        if last_raiser != seat:
            return super().act(state)

        _, strength, flush_draw, _ = info(state)
        suits = [card[1] for card in state['board'] + state['hole_cards']]
        private_draw = flush_draw and any(suits.count(card[1]) == 4 for card in state['hole_cards'])
        bluff_chance = 0.40 if private_draw else (0.20 if street == 'river' else 0.13)
        if strength >= 1.5 or (strength < 1 and self.random.random() < bluff_chance):
            size = 0.94 if street == 'turn' else 1.16
            return act_raise(state, state['bets'][seat] + size * state['pot'])
        return super().act(state)
