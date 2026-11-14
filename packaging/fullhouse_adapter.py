"""Map local dealer states and completed hands to the Fullhouse API."""

from collections import deque


class FullhouseOpponent:
    include_blinds = True

    def on_table_start(self, info):
        self.public_log = deque(maxlen=200)
        self.seat_ids = tuple(f'seat{i}' for i in range(info['num_players']))

    def on_hand_end(self, summary):
        hand = summary['hand_number']
        for event in summary['history']:
            if self.include_blinds or event['action'] not in ('small_blind', 'big_blind'):
                self.public_log.append({**event, 'hand_num': hand, 'bot_id': self.seat_ids[event['seat']]})

    def act(self, state):
        seat = state['seat']
        stacks, bets, folded = state['stacks'], state['bets'], state['folded']
        players = [{'seat': i, 'bot_id': bot_id, 'stack': stacks[i],
                    'bet_this_street': bets[i], 'is_folded': folded[i],
                    'state': 'folded' if folded[i] else 'active' if stacks[i] else 'all_in'}
                   for i, bot_id in enumerate(self.seat_ids)]
        legal = state['legal_actions']
        lower, upper = state['min_raise_to'], state['max_raise_to']
        view = {'hand_id': str(state['hand_number']), 'street': state['street'], 'seat_to_act': seat,
                'players': players, 'action_log': state['history'], 'match_action_log': list(self.public_log),
                'your_cards': state['hole_cards'], 'community_cards': state['board'],
                'pot': state['pot'], 'amount_owed': state['to_call'], 'current_bet': max(bets),
                'your_stack': stacks[seat], 'your_bet_this_street': bets[seat],
                'can_check': 'check' in legal, 'min_raise_to': lower or 0, 'max_raise_to': upper or 0,
                'big_blind': state['big_blind'], 'small_blind': state['small_blind']}
        decision = self.fullhouse_action(view)
        action = decision['action']
        if action in ('raise', 'all_in'):
            if 'raise' in legal:
                return {'action': 'raise', 'amount': max(lower, min(upper, decision.get('amount', upper)))}
            action = 'call' if state['to_call'] else 'check'
        if action in legal:
            return {'action': action}
        return {'action': 'check' if 'check' in legal else 'fold'}
