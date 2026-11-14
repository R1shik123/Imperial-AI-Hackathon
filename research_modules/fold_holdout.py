"""Score the frozen fold model on counted rounds recorded after training."""

import argparse

from fold_benchmark import build, metrics
from fold_kernel import FoldModel
from replay_dataset import load_rounds


def score(rounds):
    rows = build(rounds)
    baseline, population, adapted = [], [], []
    cold = FoldModel(1)
    index = 0
    for round_id, rnd in enumerate(rounds):
        hero = rnd['hero']
        model = FoldModel(len(rnd['players']))
        for hand_id, hand in enumerate(rnd['hands']):
            updates = []
            for decision in hand['decisions']:
                seat = decision['seat']
                if not decision['street'] or not decision['due'] or seat == hero:
                    continue
                row = rows[index]
                if row[:3] != (round_id, hand_id, seat):
                    raise ValueError('Benchmark rows disagree with the replay decisions')
                features, outcome, flags = row[3][:17], row[4], row[5]
                heads_up_open = (decision['aggressor'] == hero and decision['n_live'] == 2
                                 and decision['raises'] == 1 and decision['checked_before'])
                flags['river_sizing'] = heads_up_open and decision['street'] == 3
                flags['early_stab'] = heads_up_open and decision['street'] < 3
                baseline.append(row[7])
                population.append(cold.predict(0, features))
                adapted.append(model.predict(seat, features))
                updates.append((seat, features, outcome))
                index += 1
            for seat, features, outcome in updates:
                model.observe(seat, features, outcome)
    return rows, (('sized posterior', baseline), ('frozen logistic', population), ('logistic + seat offset', adapted))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', nargs='?', default='hands')
    parser.add_argument('--stage', default='saturday')
    parser.add_argument('--after-round', type=int, default=33)
    parser.add_argument('--through-round', type=int)
    args = parser.parse_args()
    rounds = []
    for rnd in load_rounds(args.folder):
        stage, _, number = rnd['ref'].partition('/r')
        if stage == args.stage and number.isdecimal():
            index = int(number)
            if args.after_round < index and (args.through_round is None or index <= args.through_round):
                rounds.append(rnd)
    if not rounds:
        parser.error('no eligible counted rounds')
    rows, models = score(rounds)
    print(f"{rounds[0]['ref']} through {rounds[-1]['ref']}. {len(rounds)} rounds.")
    for scope in ('all', 'river_vs_hero_hu', 'river_sizing', 'early_stab'):
        print(f'\n{scope:18s} {"model":23s} {"n":>6s} {"log loss":>9s} {"Brier":>8s} {"AUC":>7s} {"bias":>7s}')
        for name, probabilities in models:
            result = metrics(probabilities, rows, scope)
            if result is not None:
                n, loss, brier, auc, bias = result
                print(f'{"":18s} {name:23s} {n:6d} {loss:9.4f} {brier:8.4f} {auc:7.3f} {bias:+7.3f}')


if __name__ == '__main__':
    main()
