"""Re-raise single opens after another seat has called."""

from _lib import CARDS, STARTING, act_raise
from balanced import Agent as Balanced


class Agent(Balanced):
    def act(self, state):
        if (state['street'] != 'preflop' or not state['to_call']
                or state['raises_this_street'] != 1 or 'raise' not in state['legal_actions']):
            return super().act(state)

        callers = 0
        for event in reversed(state['history']):
            if event['action'] == 'raise':
                break
            callers += event['action'] == 'call' and event['seat'] != state['seat']
        if not callers:
            return super().act(state)

        a, b = (CARDS[card] for card in state['hole_cards'])
        ranks = sorted((a % 13, b % 13))
        late = (state['button'] - state['seat']) % len(state['stacks']) < 2
        wheel_ace = ranks[1] == 12 and ranks[0] <= 3 and a // 13 == b // 13
        bb, opening = state['big_blind'], max(state['bets'])
        if opening <= 6 * bb and (STARTING[a][b] >= (72 if late else 80)
                                  or wheel_ace and self.random.random() < 0.45):
            return act_raise(state, opening * (3 + 0.65 * callers))
        return super().act(state)
