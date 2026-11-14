"""Build a compact review from one official or local dealer replay."""

from collections import Counter, defaultdict
from itertools import chain, combinations
from math import comb, fsum
from pathlib import Path

from analyze_training import replay_events
from engine.cards import evaluate, to_int


def shown_share(hand, hero, board):
    """Exact share against the revealed showdown hands on this board prefix."""
    pockets = [list(map(to_int, hand['hole'][seat])) for seat in hand['showdown']]
    hero_index = list(hand['showdown']).index(str(hero))
    public = list(map(to_int, board))
    visible = set(chain(public, *pockets))
    deck = [card for card in range(52) if card not in visible]
    missing = 5 - len(public)
    share = 0.0
    for tail in combinations(deck, missing):
        runout = [*public, *tail]
        ranks = [evaluate(runout + pocket) for pocket in pockets]
        top = max(ranks)
        if ranks[hero_index] == top:
            share += 1 / ranks.count(top)
    return share / comb(len(deck), missing)


def review_hand(hand, hero, chips, position):
    """Enrich a selected hand with public pot sizes and hero information."""
    stacks = hand.get('start_stacks', hand.get('stacks')).copy()
    bets = [0] * len(stacks)
    bb = hand['bb']
    street, pot = 'preflop', 0
    board = []
    live = {seat for seat, stack in enumerate(stacks) if stack}
    raiser = None
    actions = []
    for kind, *event in hand['events']:
        if kind == 'board':
            street, board = event
            bets = [0] * len(stacks)
            raiser = None
            continue
        if kind == 'win':
            break
        seat = event[0]
        if kind == 'act':
            _, action, amount = event
            owed = min(max(bets) - bets[seat], stacks[seat])
            change = amount - bets[seat] if action == 'raise' else amount if action == 'call' else 0
            if seat == hero:
                decision = {'street': street, 'action': action, 'amount_bb': change / bb,
                            'pot_bb': pot / bb, 'to_call_bb': owed / bb}
                if owed:
                    decision['price'] = owed / (pot + owed)
                    decision['aggressor'] = raiser
                if action == 'raise':
                    decision['raise_to_bb'] = amount / bb
                    if pot + owed:
                        decision['raise_fraction'] = (change - owed) / (pot + owed)
                if (action == 'call' and board and owed >= 20 * bb
                        and set(map(str, live)) == hand['showdown'].keys()):
                    decision['shown_share'] = shown_share(hand, hero, board)
                actions.append(decision)
            if action == 'fold':
                live.remove(seat)
            elif action == 'raise':
                raiser = seat
        else:
            change = event[1] if kind == 'post' else -event[1]
        bets[seat] += change
        stacks[seat] -= change
        pot += change
    return {'hand': hand['n'], 'position': position, 'chips': chips, 'bb': chips / bb,
            'hole': hand['hole'].get(str(hero), []), 'board': hand['board'], 'actions': actions}


def summarize_round(data, source):
    """Validate one complete replay and return JSON-serializable review facts."""
    hands = data.get('hands') if isinstance(data, dict) else None
    if not isinstance(hands, list) or not hands:
        raise ValueError('expected a nonempty official round or local dealer replay')
    hero, players = data.get('seat'), data.get('players')
    if (type(hero) is not int or not isinstance(players, list) or not 0 <= hero < len(players)
            or not isinstance(players[hero], str)):
        raise ValueError('invalid replay seats')

    decisions = defaultdict(Counter)
    river_calls = defaultdict(Counter)
    river_bb = Counter()
    expensive_calls = []
    hand_ids = set()
    results = []
    for ordinal, hand in enumerate(hands, 1):
        try:
            if len(hand.get('start_stacks', hand.get('stacks'))) != len(players):
                raise ValueError('wrong number of seat stacks')
            if type(hand['n']) is not int or hand['n'] in hand_ids:
                raise ValueError('missing or repeated hand number')
            hand_ids.add(hand['n'])
            if type(hand['bb']) is not int or hand['bb'] <= 0:
                raise ValueError('invalid big blind')
            hand_calls = defaultdict(Counter)
            chips, position, _ = replay_events(hand, hero, decisions, river_calls=hand_calls)
            if 'result' in hand and hand['result'] != chips:
                raise ValueError('recorded hero result disagrees with payout')
            for band, counts in hand_calls.items():
                river_calls[band].update(counts)
                river_bb[band] += counts['net chips'] / hand['bb']
                if band == 'above 30%' and counts['calls']:
                    expensive_calls.append((counts['net chips'] / hand['bb'], chips, position, hand))
        except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise ValueError(f'replay hand {ordinal}: {exc}') from exc
        results.append((chips / hand['bb'], chips, position, hand))

    metadata = data.get('round') or {}
    if not isinstance(metadata, dict):
        raise ValueError('invalid round metadata')
    known = metadata.get(players[hero], metadata) if 'ref' not in data else metadata
    if not isinstance(known, dict):
        raise ValueError('invalid hero round metadata')
    total = sum(row[1] for row in results)
    if 'chips' in known and known['chips'] != total:
        raise ValueError('round chip result disagrees with payouts')
    health_fields = ('decisions', 'timeouts', 'errors', 'bank_out', 'missed', 'illegal', 'avg_ms', 'max_ms', 'ms', 'think_s',
                     'accepted_percentiles_ms')
    health = {key: known[key] for key in health_fields if known.get(key) is not None}
    misses = ('timeouts', 'errors', 'bank_out')
    if all(key in health for key in misses):
        health['missed'] = sum(health[key] for key in misses)
    ranked = sorted(results, key=lambda row: row[0])
    losses = [review_hand(hand, hero, chips, position) for bb, chips, position, hand in ranked[:3] if bb < 0]
    wins = [review_hand(hand, hero, chips, position) for bb, chips, position, hand in reversed(ranked[-3:]) if bb > 0]
    bands = {}
    for band in ('up to 30%', 'above 30%'):
        bands[band] = {key: river_calls[band][key] for key in ('opportunities', 'calls', 'payouts', 'net chips')}
        bands[band]['net_bb'] = river_bb[band]
    ranked_calls = sorted(expensive_calls, key=lambda row: row[0])
    examples = [row for row in ranked_calls[:2] if row[0] < 0]
    examples += [row for row in ranked_calls[-1:] if row[0] > 0]
    river_examples = []
    for after_call_bb, chips, position, hand in examples:
        detail = review_hand(hand, hero, chips, position)
        detail['river_call'] = next(action for action in detail['actions']
                                    if action['street'] == 'river' and action['action'] == 'call')
        detail['after_call_bb'] = after_call_bb
        river_examples.append(detail)

    review_points = []
    suspect_calls = [(hand, action) for hand in losses for action in hand['actions']
                     if 'shown_share' in action and action['price'] - action['shown_share'] >= 0.10]
    if suspect_calls:
        ids = ', '.join(str(hand['hand']) for hand, _ in suspect_calls)
        review_points.append({
            'observation': f'Large calls in hands {ids} needed at least ten points more equity than the revealed hands allowed.',
            'next_test': 'Check the bettor’s line and match both bluff and value opponents in the local test.',
        })
    expensive = bands['above 30%']
    if expensive['calls'] and expensive['net_bb'] < 0:
        review_points.append({
            'observation': (f"The costly river band lost chips across {expensive['calls']} "
                            f"terminal calls, with {expensive['payouts']} payouts."),
            'next_test': ('Inspect river price and opponent strength on these lines. Test a narrower call rule '
                          'on fresh paired deals and include the winning calls in review.'),
        })
    if health.get('missed', 0):
        review_points.append({
            'observation': f"The round recorded {health['missed']} missed decisions.",
            'next_test': 'Review local failure samples and response latency under the same decision limit.',
        })
    if not review_points:
        review_points.append({
            'observation': 'The win and loss examples are the largest realized outcomes in this round.',
            'next_test': 'Compare recurring action patterns on fresh paired deals before changing the policy.',
        })

    return {
        'source': str(source), 'round_ref': data.get('ref', data.get('seed')),
        'seats': len(players), 'hero_seat': hero, 'hands': len(hands), 'chips': total,
        'bb_per_100': fsum(row[0] for row in results) * 100 / len(hands),
        'version': known.get('version'), 'bot_sha256': data.get('bot_sha256') or known.get('bot_sha256'),
        'decision_limit_ms': data.get('decision_limit_ms'), 'round_bank_ms': data.get('round_bank_ms'),
        'health': health, 'failures': data.get('first_failures', []),
        'river_calls': bands, 'river_examples': river_examples,
        'wins': wins, 'losses': losses, 'review_points': review_points,
    }


def action_text(action):
    text = f"{action['street']} {action['action']}"
    if 'raise_to_bb' in action:
        text += f" to {action['raise_to_bb']:g} BB"
        if 'raise_fraction' in action:
            text += f" ({action['raise_fraction']:.0%} pot after matching)"
    elif action['action'] == 'call':
        text += f" {action['amount_bb']:g} BB"
    if 'price' in action and action['action'] in ('call', 'fold'):
        text += f" ({action['price']:.0%} required share)"
    if 'shown_share' in action:
        text += f" with {action['shown_share']:.0%} share against the revealed hands"
    return text


def render_summary(summary):
    """Render the review body without team metadata or hidden cards."""
    body = [
        f"**{summary['bb_per_100']:+.1f} bb/100** ({summary['chips']:+,} chips), "
        f"{summary['hands']:,} hands at {summary['seats']} seats."
    ]
    ref = summary['round_ref']
    identity = [f"Replay {ref if ref is not None else Path(summary['source']).name}"]
    if summary['version'] is not None:
        identity.append(f"bot version {summary['version']}")
    elif summary['bot_sha256'] is None:
        identity.append('bot version unknown')
    if summary['bot_sha256']:
        identity.append(f"bot SHA `{summary['bot_sha256'][:12]}`")
    body.append(', '.join(identity) + '.')

    health = summary['health']
    timing = []
    if 'missed' in health:
        timing.append(f"{health['missed']} missed decisions")
    for key, label in (('timeouts', 'timeouts'), ('errors', 'errors'), ('bank_out', 'bank fallbacks'),
                       ('illegal', 'illegal replies')):
        if key in health:
            timing.append(f"{health[key]} {label}")
    if 'accepted_percentiles_ms' in health:
        percentiles = health['accepted_percentiles_ms']
        timing.extend(f"accepted {p} {percentiles[p]:.3f} ms" for p in ('p95', 'p99', 'p100') if p in percentiles)
    elif 'max_ms' in health:
        timing.append(f"{health['max_ms']:.3f} ms max recorded")
    if 'ms' in health:
        timing.append(f"{health['ms'] / 1000:.2f} s of recorded decision time")
    elif 'think_s' in health:
        timing.append(f"{health['think_s']:.2f} s of reported decision time")
    if timing:
        body.append(', '.join(timing) + '.')
    if summary['decision_limit_ms'] is not None:
        body.append(f"Local decision limit {summary['decision_limit_ms']:g} ms.")
    if summary['failures']:
        body.append('')
    for sample in summary['failures'][:3]:
        body.append(f"- Hand {sample['hand']} on the {sample['street']} ({sample['reason']}).")

    for title, key in (('Largest wins', 'wins'), ('Largest losses', 'losses')):
        if summary[key]:
            body.extend(('', f'**{title}**', ''))
        for hand in summary[key]:
            hero = ' '.join(hand['hole']) or 'unrecorded'
            board = ' '.join(hand['board']) or 'undealt'
            line = ', '.join(action_text(action) for action in hand['actions'])
            detail = f". Actions were {line}" if line else ''
            body.append(f"- Hand {hand['hand']}, {hand['bb']:+.1f} BB. Hero `{hero}`, board `{board}`{detail}.")

    if any(band['opportunities'] for band in summary['river_calls'].values()):
        body.extend(('', '**First river wager faced**', '',
                     '| Required share | Opportunities | Terminal calls | Any payout | Payout minus call |',
                     '| --- | ---: | ---: | ---: | ---: |'))
        for name, band in summary['river_calls'].items():
            body.append(f"| {name} | {band['opportunities']} | {band['calls']} | {band['payouts']} | "
                        f"{band['net_bb']:+.1f} BB |")
    if summary['river_examples']:
        body.extend(('', '**Costly river calls to review**', ''))
        for hand in summary['river_examples']:
            call = hand['river_call']
            hole, board = ' '.join(hand['hole']), ' '.join(hand['board'])
            body.append(f"- Hand {hand['hand']}, {hand['after_call_bb']:+.1f} BB after the call. "
                        f"Hero `{hole}`, board `{board}`. {action_text(call)}.")
    body.extend(('', '**What to test**', ''))
    for point in summary['review_points']:
        body.append(f"- {point['observation']} {point['next_test']}")
    return '\n'.join(body) + '\n'
