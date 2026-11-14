"""Offline opponent adapter for Lucas Hsu's published Fullhouse finalist."""

import importlib.util
from pathlib import Path


class Agent:
    def on_table_start(self, info):
        source = Path(__file__).resolve().parents[1] / 'training-data' / 'lucas_bot.py'
        spec = importlib.util.spec_from_file_location('lucas_bot', source)
        self.bot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.bot)
        self.bot.random.seed(716 + info['seat'])

    def act(self, state):
        seat = state['seat']
        stacks, bets = state['stacks'], state['bets']
        players = []
        for i, stack in enumerate(stacks):
            folded = state['folded'][i]
            players.append({'seat': i, 'bot_id': f'seat{i}', 'stack': stack,
                            'bet_this_street': bets[i], 'is_folded': folded,
                            'state': 'folded' if folded else 'active' if stack else 'all_in'})
        view = {'hand_id': str(state['hand_number']), 'street': state['street'],
                'seat_to_act': seat, 'players': players, 'action_log': state['history'],
                'your_cards': state['hole_cards'], 'community_cards': state['board'],
                'pot': state['pot'], 'amount_owed': state['to_call'], 'current_bet': max(bets),
                'your_stack': stacks[seat], 'your_bet_this_street': bets[seat],
                'can_check': 'check' in state['legal_actions'],
                'min_raise_to': state['min_raise_to'] or 0, 'max_raise_to': state['max_raise_to'],
                'big_blind': state['big_blind'], 'small_blind': state['small_blind']}
        return self.bot.decide(view)
