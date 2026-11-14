"""Drive a local Imperial bot against AI Poker Arena's hosted opponents.

Each seeded, unranked match is one hand so every seat starts at 100 BB.
The local agent and its decision bank persist across the whole batch.
"""

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
from pathlib import Path
from urllib.parse import urlencode

from engine.players import SubprocessPlayer


HOST = 'aipokerstar.com'
STARTING_STACK, SMALL_BLIND, BIG_BLIND = 2000, 10, 20
DECISION_MS, ROUND_BANK_MS = 10.0, 10000
POLICIES = ('tight', 'equity-v2', 'pressure', 'opponent-model', 'gto-lite', 'call',
            'equity', 'short-stack-nash', 'random', 'minraise', 'fold')
HERO_NAME = 'Imperial practice driver'
# The public API accepts source or a built-in policy for each seat. With
# autoRun disabled, we drive this placeholder ourselves on every hero turn.
PLACEHOLDER = "module.exports = v => ({action: v.legalActions.canCheck ? 'check' : 'fold'});"


class Arena:
    def __init__(self):
        self.connection = HTTPSConnection(HOST, timeout=20)

    def request(self, path, body=None):
        method = 'POST' if body is not None else 'GET'
        data = json.dumps(body) if body is not None else None
        try:
            self.connection.request(method, path, data, {'Content-Type': 'application/json'})
            response = self.connection.getresponse()
            raw = response.read()
        except (HTTPException, OSError) as exc:
            # A failed mutating call may have reached the service. End the
            # run and keep completed hands rather than resubmitting a move.
            raise RuntimeError(f'Arena {method} failed ({type(exc).__name__})') from None
        if response.status not in (200, 201):
            # The private view URL and response can contain seat credentials.
            raise RuntimeError(f'Arena returned HTTP {response.status} during {method}')
        return json.loads(raw)


def history_for(actions, seats, offset, small, big):
    """Translate street totals and chip deltas to the Imperial action stream."""
    history = []
    stacks = [STARTING_STACK] * seats
    bets = [0] * seats
    for seat, name, value in ((small, 'small_blind', SMALL_BLIND), (big, 'big_blind', BIG_BLIND)):
        bets[seat] = value
        stacks[seat] -= value
        history.append({'seat': (seat + offset) % seats, 'street': 'preflop',
                        'action': name, 'amount': value})
    street = 'preflop'
    for event in actions:
        seat = event['seat']
        action = event['action']
        if event['street'] != street:
            street = event['street']
            bets = [0] * seats
        paid = stacks[seat] - event['stackAfter']
        if action in ('bet', 'raise', 'allin', 'all_in'):
            total = bets[seat] + paid
            action = 'raise' if total > max(bets) else 'call'
        elif action not in ('fold', 'check', 'call'):
            raise ValueError(f'Unknown Arena action {action!r}')
        amount = bets[seat] + paid if action == 'raise' else paid if action == 'call' else 0
        bets[seat] += paid
        stacks[seat] -= paid
        history.append({'seat': (seat + offset) % seats, 'street': street,
                        'action': action, 'amount': amount})
    return history


def imperial_state(view, seats, offset, hand_number):
    by_seat = {row['seat']: row for row in view['seats']}
    rows = [by_seat[(i - offset) % seats] for i in range(seats)]
    actions = view['legalActions']
    history = history_for(view['actions'], seats, offset, view['smallBlind'], view['bigBlind'])
    legal = [action for action in ('fold', 'check', 'call') if actions['can' + action.title()]]
    if actions['canBet'] or actions['canRaise']:
        legal.append('raise')
    street = view['street']
    return {
        'type': 'act', 'hand_number': hand_number, 'street': street, 'seat': 0,
        'button': (view['button'] + offset) % seats, 'hole_cards': view['holeCards'],
        'board': view['board'], 'small_blind': SMALL_BLIND, 'big_blind': BIG_BLIND,
        'blind_level': 0, 'pot': view['pot'], 'stacks': [row['stack'] for row in rows],
        'bets': [row['bet'] for row in rows],
        'folded': [row['folded'] or not row['hasCards'] for row in rows],
        'to_call': actions['callAmount'],
        'min_raise_to': min(actions['minBet'], actions['maxBet']) if 'raise' in legal else None,
        'max_raise_to': actions['maxBet'] if 'raise' in legal else None,
        'legal_actions': legal, 'betting': 'no_limit', 'raise_cap': None,
        'raises_this_street': sum(e['street'] == street and e['action'] == 'raise' for e in history),
        'history': history,
    }


def arena_action(reply, state, view):
    """Apply the Imperial dealer's default actions and translate bet semantics."""
    response = reply or {}
    action = str(response.get('action', '')).lower()
    legal = state['legal_actions']
    if action in ('raise', 'bet', 'all_in', 'allin'):
        if 'raise' not in legal:
            return {'action': 'call' if 'call' in legal else 'check'}, True
        low, high = state['min_raise_to'], state['max_raise_to']
        malformed = False
        if action in ('all_in', 'allin'):
            amount = high
        else:
            try:
                amount = int(response.get('amount'))
            except (TypeError, ValueError, OverflowError):
                amount = low
                malformed = True
        size = max(low, min(high, amount))
        limits = view['legalActions']
        if size < limits['minBet'] and limits['canAllIn']:
            return {'action': 'allin'}, malformed or size != amount
        return {'action': 'bet' if limits['canBet'] else 'raise', 'amount': size}, malformed or size != amount
    if action in legal:
        return {'action': action}, False
    return {'action': 'check' if 'check' in legal else 'fold'}, bool(reply)


def play_hand(arena, player, policies, memory, hand_number, seed):
    count = len(policies) + 1
    offset = (hand_number - 1) % count
    hero_seat = (-offset) % count
    roster = [{'name': HERO_NAME, 'source': PLACEHOLDER}]
    for logical_seat, policy in enumerate(policies, 1):
        entry = {'name': f'{logical_seat}-{policy}', 'policy': policy}
        if logical_seat in memory:
            entry['memoryToken'] = memory[logical_seat]
        roster.append(entry)
    created = arena.request('/api/matches', {
        'players': roster[offset:] + roster[:offset], 'startingStack': STARTING_STACK,
        'smallBlind': SMALL_BLIND, 'bigBlind': BIG_BLIND, 'maxHands': 1,
        'seed': f'{seed}:{hand_number}', 'autoRun': False,
    })
    match_id = created['matchId']
    base = f'/api/matches/{match_id}'
    if created['statsEligible']:
        raise RuntimeError(f'Match {match_id} was marked ranked')
    for seat in created['seats']:
        if 'memoryToken' in seat:
            memory[(seat['seat'] + offset) % count] = seat['memoryToken']
    key = created['seatKeys'][hero_seat]
    snapshot = arena.request(base)
    initial = snapshot['currentHand']
    if (initial['board'] or initial['actions'] or len(initial['seats']) != count
            or any(row['stack'] + row['bet'] != STARTING_STACK for row in initial['seats'])
            or snapshot['config']['blinds'] != {'small': SMALL_BLIND, 'big': BIG_BLIND}):
        raise RuntimeError(f'Match {match_id} did not start in the requested format')
    decisions = []
    hero_cards = []
    while snapshot['phase'] == 'running':
        if player.dead:
            raise RuntimeError(f'The local bot exited during match {match_id}')
        if snapshot['currentHand']['toAct'] == hero_seat:
            query = urlencode({'seat': hero_seat, 'seatKey': key})
            view = arena.request(f'{base}/view?{query}')['view']
            state = imperial_state(view, count, offset, hand_number)
            hero_cards = state['hole_cards']
            reply = player.act(state)
            action, adjusted = arena_action(reply, state, view)
            arena.request(f'{base}/act', {'seat': hero_seat, 'seatKey': key, **action})
            decisions.append({'state': state, 'reply': reply, 'sent': action, 'adjusted': adjusted})
        else:
            # This seat belongs to a built-in opponent. One action per tick
            # prevents the platform from ever playing the hero placeholder.
            step = arena.request(f'{base}/act', {'auto': True, 'steps': 1})
            if not step['advanced']:
                raise RuntimeError(f'Arena stopped advancing match {match_id}')
        snapshot = arena.request(base)
    if snapshot['phase'] != 'finished':
        raise RuntimeError(f'Match {match_id} ended in phase {snapshot["phase"]!r}')

    replay = arena.request(f'{base}/replay')
    result = snapshot['lastResult']
    history = history_for([e['action'] for e in replay['entries'] if e['t'] == 'action'],
                          count, offset, initial['smallBlind'], initial['bigBlind'])
    stacks = [result['stacksAfter'][(i - offset) % count] for i in range(count)]
    if result['hand'] != 1 or len(result['dealtSeats']) != count or sum(stacks) != STARTING_STACK * count:
        raise RuntimeError(f'Stack total mismatch after match {match_id}')
    summary = {'type': 'hand_end', 'hand_number': hand_number, 'board': result['board'],
               'shown': {str((p['seat'] + offset) % count): p['holeCards'] for p in result['showdown']},
               'winners': [{'seat': (p['seat'] + offset) % count, 'amount': p['amount'],
                            'hand': p.get('handDesc')} for p in result['winners']],
               'history': history, 'stacks': stacks}
    player.hand_end(summary)
    return {'match_id': match_id, 'hand_number': hand_number, 'hero_seat': hero_seat,
            'button': (initial['button'] + offset) % count, 'hero_cards': hero_cards,
            'decisions': decisions, 'summary': summary, 'chips': stacks[0] - STARTING_STACK,
            'sb': SMALL_BLIND, 'bb': BIG_BLIND}


def run_batch(args, directory, source):
    directory.mkdir(parents=True, exist_ok=False)
    bot_hash = sha256(source.read_bytes()).hexdigest()
    arena = Arena()
    player = SubprocessPlayer(source, timeout_ms=DECISION_MS, bank_ms=ROUND_BANK_MS)
    chips = []
    adjustments = 0
    memory = {}
    try:
        player.start_table(0, {'seat': 0, 'num_players': args.seats, 'format': 'fixed_hands',
                               'hands': args.hands, 'starting_stack': STARTING_STACK,
                               'stacks_reset_each_hand': True, 'small_blind': SMALL_BLIND,
                               'big_blind': BIG_BLIND, 'betting': 'no_limit', 'raise_cap': None})
        if player.load_error or player.dead:
            raise RuntimeError(f'Could not start local bot {source}')
        for hand_number in range(1, args.hands + 1):
            hand = play_hand(arena, player, args.lineup, memory, hand_number, args.seed)
            (directory / f'{hand_number:04d}.json').write_text(json.dumps(hand) + '\n', encoding='utf-8')
            chips.append(hand['chips'])
            adjustments += sum(d['adjusted'] for d in hand['decisions'])
            print(f'Hand {hand_number}/{args.hands}: {hand["chips"]:+d} chips ({hand["match_id"]})', flush=True)
    finally:
        player.close()
        arena.connection.close()
        stats = {'bot_sha256': bot_hash, 'seed': args.seed,
                 'opponents': args.lineup, 'seat_count': args.seats, 'completed': len(chips),
                 'chips': sum(chips), 'adjustments': adjustments,
                 'bb100': sum(chips) * 100 / (BIG_BLIND * len(chips)) if chips else None,
                 'decision_limit_ms': DECISION_MS, 'round_bank_ms': ROUND_BANK_MS,
                 'decision_total_ms': round(player.stats.total_ms, 3), **player.stats.as_dict()}
        (directory / 'report.json').write_text(json.dumps(stats, indent=2) + '\n', encoding='utf-8')
    print(f'{source.name}: {stats["bb100"]:+.1f} bb/100 over {len(chips)} hands, '
          f'{stats["timeouts"]} timeouts, {stats["errors"]} errors, '
          f'{stats["bank_out"]} bank fallbacks. Logs: {directory}')
    return chips


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bot', type=Path)
    parser.add_argument('--vs', type=Path, help='baseline bot for paired comparison')
    parser.add_argument('--seats', type=int, choices=(7, 8), default=8)
    parser.add_argument('--hands', type=int, default=8)
    parser.add_argument('--seed', type=int, default=741)
    parser.add_argument('--opponent', action='append', choices=POLICIES, default=[])
    parser.add_argument('--record', type=Path, default=Path('training-data') / 'arena')
    args = parser.parse_args()
    args.lineup = (args.opponent + list(POLICIES))[:args.seats - 1]
    if not 1 <= args.hands <= 1000 or len(args.opponent) >= args.seats:
        parser.error('use 1–1000 hands and leave a seat for the bot')
    if sys.version_info[:2] != (3, 12):
        parser.error('run with Python 3.12 to match Imperial')
    for source in filter(None, (args.bot, args.vs)):
        if not source.is_file() or source.stat().st_size > 200 * 1024:
            parser.error(f'{source} must be a bot file no larger than 200 KB')
    run = args.record / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    candidate = run_batch(args, run / 'candidate', args.bot)
    if args.vs:
        baseline = run_batch(args, run / 'baseline', args.vs)
        differences = [(a - b) * 100 / BIG_BLIND for a, b in zip(candidate, baseline)]
        print(f'Paired result: {statistics.mean(differences):+.1f} bb/100 over {args.hands} hands')


if __name__ == '__main__':
    main()
