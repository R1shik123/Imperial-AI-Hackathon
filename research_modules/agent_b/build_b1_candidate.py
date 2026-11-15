"""Build the B1 candidate: v6 plus a fold-only pooled model for heads-up river calls.

B1 acts only where v6 would call a river bet heads-up with a mid pair, top pair or two pair
(0.30 <= tier < 0.90) against an opponent with chips behind. It predicts our share of the final pot
from public line features and our tier, and folds when that share is below the price. It never turns
a fold into a call and leaves raises, sets and better, and every other street unchanged.

Coefficients are model M1 in model_b1.json, fitted on internal full-information replays of v6 (seed
range 11xxxxx). Features match river_dataset.py exactly.

    python research_modules/agent_b/build_b1_candidate.py bot.py <candidate.py>
"""

import argparse
import json
from pathlib import Path

MODEL = Path(__file__).with_name('model_b1.json')
FEATURES = ['intercept', 'boardish', 'midpair', 'toppair', 'board2p', 'twopair', 'set+', 'log_bet_frac', 'is_raise',
            'b_large_turn', 'b_large_flop', 'b_large_both', 'b_pre_aggr', 'paired', 'flush3', 'straight3',
            'eight_seats', 'allin']

B1_SOURCE = '''# B1 river call check (Agent B, 15 Nov 2026). Pooled logistic model of our share of the final pot when
# we face a heads-up river bet, fitted on internal full-information replays of v6. Fold-only.
B1_BETA = {beta}
B1_TIER_BOUNDS = (0.115, 0.30, 0.50, 0.65, 0.80, 0.90, 9.0)


def b1_features(state, villain, tier, board):
    seat, pot, stacks, bets = state['seat'], state['pot'], state['stacks'], state['bets']
    due = max(bets) - bets[seat]
    seats = len(stacks)
    street_bets = [0] * seats
    current = level = total = 0
    large = [0, 0, 0, 0]
    pre_aggressor = None
    for event in state['history']:
        street = STREETS[event['street']]
        if street != current:
            street_bets = [0] * seats
            current = street
            level = 0
        player, action, amount = event['seat'], event['action'], event['amount']
        if action == 'call':
            added = amount
        elif action in ('raise', 'small_blind', 'big_blind'):
            if action == 'raise':
                if not street:
                    pre_aggressor = player
                elif player == villain and amount - level >= 0.5 * max(1, total):
                    large[street] = 1
            added = amount - street_bets[player]
        else:
            continue
        street_bets[player] += added
        total += added
        level = max(level, street_bets[player])
    ranks = [card % 13 for card in board]
    suits = [card // 13 for card in board]
    distinct = set(ranks)
    paired = len(distinct) < len(ranks)
    if 12 in distinct:
        distinct.add(-1)
    run = max(sum(low <= rank < low + 5 for rank in distinct) for low in range(-1, 9))
    x = [1.0] + [float(low <= tier < high) for low, high in zip(B1_TIER_BOUNDS, B1_TIER_BOUNDS[1:])]
    x += [log(max(0.05, due / max(1, pot - due))), float(bets[seat] > 0), float(large[2]), float(large[1]),
          float(large[1] and large[2]), float(pre_aggressor == villain), float(paired),
          float(max(suits.count(suit) for suit in set(suits)) >= 3), float(run >= 3), float(seats == 8),
          float(due >= stacks[seat])]
    return x


def b1_share(x):
    return 1.0 / (1.0 + exp(-sum(b * v for b, v in zip(B1_BETA, x))))


def b1_river_fold(state, villain, tier, board):
    seat, pot, stacks, bets = state['seat'], state['pot'], state['stacks'], state['bets']
    due = max(bets) - bets[seat]
    paid = min(due, stacks[seat])
    if paid <= 0:
        return False
    price = paid / (pot - due + 2 * paid)
    return b1_share(b1_features(state, villain, tier, board)) < price


class Agent:'''


def candidate_source(source, beta):
    def replace(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f'Expected one matching integration point: {old!r}')
        source = source.replace(old, new)

    replace('from itertools import combinations', 'from itertools import combinations\nfrom math import exp, log')
    replace('class Agent:', B1_SOURCE.format(beta=repr(tuple(beta))))
    replace('''                return raise_to(state, max(bets) + 0.68 * (pot + call))
            return CALL''', '''                return raise_to(state, max(bets) + 0.68 * (pot + call))
            if river and active and len(opponents) == 1 and 0.30 <= tier < 0.90 and \\
                    b1_river_fold(state, opponents[0], tier, board):
                return FOLD
            return CALL''')
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    if args.baseline.resolve() == args.candidate.resolve():
        parser.error('choose a separate path for the candidate')
    model = json.loads(MODEL.read_text(encoding='utf-8'))
    if model['features_base'] != FEATURES or len(model['M1']) != len(FEATURES):
        raise ValueError('model_b1.json feature order changed')
    source = candidate_source(args.baseline.read_text(encoding='utf-8-sig'), model['M1'])
    compile(source, str(args.candidate), 'exec')
    args.candidate.parent.mkdir(parents=True, exist_ok=True)
    args.candidate.write_text(source, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
