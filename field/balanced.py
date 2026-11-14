"""Deterministic, moderately aggressive sparring opponent for local tests."""

from collections import Counter
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.cards import evaluate, to_int


class Agent:
    def on_table_start(self, info):
        self.random = Random(3221 + info['seat'])

    def act(self, state):
        hole = tuple(map(to_int, state['hole_cards']))
        board = tuple(map(to_int, state['board']))
        seat, call, bb = state['seat'], state['to_call'], state['big_blind']
        pot = state['pot']
        rank_a, rank_b = sorted(card >> 2 for card in hole)
        raises = state['raises_this_street']
        lo, hi = state['min_raise_to'], state['max_raise_to']

        def bet(amount):
            return {'action': 'raise', 'amount': max(lo, min(hi, int(amount)))}

        if not board:
            suited = hole[0] % 4 == hole[1] % 4
            pair = rank_a == rank_b
            late = (state['button'] - seat) % len(state['stacks']) <= 1
            open_score = 17 if late else 19
            quality = rank_a + rank_b + 3 * suited + 7 * pair
            premium = (pair and rank_a >= 9) or (rank_b == 12 and rank_a >= 10)
            if lo is not None and ((raises == 0 and quality >= open_score) or premium and raises <= 1):
                return bet(max(state['bets']) * 3 if raises else (3 + sum(chips == bb for chips in state['bets']) - 1) * bb)
            if not call or premium or (quality >= open_score and call <= 3 * bb and raises <= 1):
                return {'action': 'call' if call else 'check'}
            return {'action': 'fold'}

        category, top_rank, *_ = evaluate(hole + board)
        board_ranks = Counter(card >> 2 for card in board)
        own_pair = rank_a == rank_b or rank_a in board_ranks or rank_b in board_ranks
        top_or_overpair = own_pair and category == 1 and top_rank >= max(board_ranks)
        own_two_pair = category == 2 and (rank_a in board_ranks or rank_b in board_ranks or rank_a == rank_b)
        made = category >= 3 or own_two_pair
        if len(board) == 5 and evaluate(hole + board) == evaluate(board):
            made = False
        draw = len(board) != 5 and 4 in Counter(card % 4 for card in hole + board).values()
        single_bet = raises < 2 and call <= pot * .42
        bluff = state['folded'].count(False) <= 2 and self.random.random() < .12
        if lo is not None and (made and raises == 0 or category >= 4 and made and raises == 1
                               or not call and (top_or_overpair or draw or bluff)):
            return bet(state['bets'][seat] + call + (pot + call) * (.76 if made else .55))
        if not call:
            return {'action': 'check'}
        if made or single_bet and (top_or_overpair or draw or own_pair and call <= pot * .2):
            return {'action': 'call'}
        return {'action': 'fold'}
