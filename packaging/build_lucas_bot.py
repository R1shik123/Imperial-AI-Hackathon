"""Build a competition-ready single-file bot from Lucas Hsu's published Fullhouse finalist.

    python3 packaging/build_lucas_bot.py path/to/lucas_bot.py [-o packaging/lucas_bot_packaged.py]

Source (MIT): https://github.com/lucashsu007-create/fullhouse-hackathon-write-up-repo
pinned file hero_bots/bot_v16_squeeze_C_metacap/bot.py @ 8b98ee3e, SHA-256
ffa1ac5083482a96b240ce2a3dcff8f329333184f9006231d0c42bbbc877810a (checked below).

What the build changes, and why:
  1. Use native eval7 where installed. A standard-library shim provides Card, evaluate and
     HandRange on hosts without the extension, so the equity engine still runs.
  2. Time budgets: the bot was tuned for Fullhouse's 2 s/action (0.2-0.45 s per equity call).
     Imperial allows 10 ms/decision and 10 s/1,000 hands, so the per-call budget becomes a
     module global (default 2.5 ms) that the Agent lowers as the round's bank is used up.
  3. An Agent class adapts Imperial's state/history to the bot's Fullhouse-style view, resets
     the bot's module-level opponent stats at each table, and also feeds the full end-of-hand
     history into the stats (upstream only learned from hands it got to act in).
No strategy constants are changed.
"""
import argparse
import hashlib
import sys
from pathlib import Path

EXPECTED_SHA = 'ffa1ac5083482a96b240ce2a3dcff8f329333184f9006231d0c42bbbc877810a'

HEADER = '''# Imperial AI Hack packaging of Lucas Hsu's Fullhouse finalist bot (v16_squeeze_C_metacap).
# Upstream: github.com/lucashsu007-create/fullhouse-hackathon-write-up-repo @ 8b98ee3e (MIT licence).
# Built by packaging/build_lucas_bot.py: eval7 with a stdlib fallback, 10 ms time budgets, Imperial
# Agent adapter. Strategy code below the shim is upstream except the asserted budget edits.
#
# MIT License. Copyright (c) 2026 lucashsu007-create. Permission is hereby granted, free of
# charge, to any person obtaining a copy of this software and associated documentation files,
# to deal in the Software without restriction, subject to including this copyright notice and
# permission notice in all copies or substantial portions of the Software. THE SOFTWARE IS
# PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND. Full text: LICENSE in the upstream repository.
'''

SHIM = r'''
# ---------------------------------------------------------------------------
# Pure-stdlib stand-in for the parts of eval7 this bot uses.
# ---------------------------------------------------------------------------
class _Eval7Shim:
    _RANKS = '23456789TJQKA'
    _SUITS = 'cdhs'
    _MASK = (1 << 13) - 1

    class Card(int):
        __slots__ = ()

        def __new__(cls, name):
            if isinstance(name, int):
                return int.__new__(cls, name)
            r = _Eval7Shim._RANKS.index(name[0].upper())
            s = _Eval7Shim._SUITS.index(name[1].lower())
            return int.__new__(cls, s * 13 + r)

        def __str__(self):
            return _Eval7Shim._RANKS[self % 13] + _Eval7Shim._SUITS[self // 13]

        __repr__ = __str__

    @staticmethod
    def _straight_high(mask):
        runs = mask & (mask << 1) & (mask << 2) & (mask << 3) & (mask << 4)
        if runs:
            return runs.bit_length()
        return 4 if mask & 0x100f == 0x100f else 0

    @staticmethod
    def _kickers(mask, count):
        result = 0
        for _ in range(count):
            rank = mask.bit_length()
            result = (result << 4) | rank
            mask ^= 1 << (rank - 1)
        return result << ((5 - count) * 4)

    @classmethod
    def _rank(cls, cards):
        M = cls._MASK
        a = cards & M
        b = (cards >> 13) & M
        c = (cards >> 26) & M
        d = cards >> 39
        ranks = a | b | c | d
        S = cls._STRAIGHTS
        K = cls._kickers
        if bin(ranks).count('1') >= 5:
            for suited in (a, b, c, d):
                if bin(suited).count('1') >= 5:
                    straight = S[suited]
                    if straight:
                        return (8 << 20) | (straight << 16)
                    return (5 << 20) | K(suited, 5)
        four = a & b & c & d
        if four:
            return (7 << 20) | (four.bit_length() << 16) | ((ranks ^ four).bit_length() << 12)
        pairs = (a & b) | (c & d) | ((a | b) & (c | d))
        trips = ((a & b) & (c | d)) | ((c & d) & (a | b))
        if trips:
            top = trips.bit_length()
            other = pairs ^ (1 << (top - 1))
            if other:
                return (6 << 20) | (top << 16) | (other.bit_length() << 12)
        straight = S[ranks]
        if straight:
            return (4 << 20) | (straight << 16)
        if trips:
            return (3 << 20) | (top << 16) | (K(ranks ^ trips, 2) >> 4)
        if pairs:
            high = pairs.bit_length()
            remaining = pairs ^ (1 << (high - 1))
            if remaining:
                low = remaining.bit_length()
                rest = ranks ^ (1 << (high - 1)) ^ (1 << (low - 1))
                return (2 << 20) | (high << 16) | (low << 12) | (rest.bit_length() << 8)
            return (1 << 20) | (high << 16) | (K(ranks ^ pairs, 3) >> 4)
        return K(ranks, 5)

    @classmethod
    def evaluate(cls, cards):
        mask = 0
        for c in cards:
            mask |= 1 << c
        return cls._rank(mask)

    class HandRange:
        def __init__(self, text):
            R = _Eval7Shim._RANKS
            card = _Eval7Shim.Card
            seen = set()
            hands = []

            def add(r1, r2, kind):
                for s1 in range(4):
                    for s2 in range(4):
                        if r1 == r2 and s2 <= s1:
                            continue
                        if r1 != r2 and ((kind == 's' and s1 != s2) or (kind == 'o' and s1 == s2)):
                            continue
                        c1, c2 = card(s1 * 13 + r1), card(s2 * 13 + r2)
                        key = (min(c1, c2), max(c1, c2))
                        if key not in seen:
                            seen.add(key)
                            hands.append(((c1, c2), 1.0))

            for token in text.replace(' ', '').split(','):
                if not token:
                    continue
                plus = token.endswith('+')
                token = token.rstrip('+')
                hi, lo = R.index(token[0]), R.index(token[1])
                kind = token[2] if len(token) > 2 else ''
                if hi == lo:
                    for r in range(lo, 13 if plus else lo + 1):
                        add(r, r, '')
                    continue
                if hi < lo:
                    hi, lo = lo, hi
                for r in range(lo, hi if plus else lo + 1):
                    add(hi, r, kind)
            self.hands = hands


_Eval7Shim._STRAIGHTS = tuple(_Eval7Shim._straight_high(m) for m in range(8192))
'''

ADAPTER = r'''

# ---------------------------------------------------------------------------
# Imperial AI Hack adapter.
# ---------------------------------------------------------------------------
_BANK_SECONDS = 10.0


class Agent:
    """Imperial interface: on_table_start(info), act(state), on_hand_end(summary)."""

    def __init__(self):
        self.seat = 0
        self.spent = 0.0
        self.hands_left = 1000

    def on_table_start(self, info):
        global _EQ_TIME_BUDGET
        PLAYER_STATS.clear()
        _APPLIED.clear()
        LAST_READ.clear()
        self.seat = info.get('seat', 0)
        self.hands_left = info.get('hands', 1000) or 1000
        self.spent = 0.0
        _EQ_TIME_BUDGET = 0.0025

    @staticmethod
    def _view(state, history):
        stacks, bets, folded = state['stacks'], state['bets'], state['folded']
        players = []
        for i, stack in enumerate(stacks):
            players.append({'seat': i, 'bot_id': 'seat%d' % i, 'stack': stack,
                            'bet_this_street': bets[i], 'is_folded': folded[i],
                            'state': 'folded' if folded[i] else 'active' if stack else 'all_in'})
        seat = state['seat']
        return {'hand_id': str(state['hand_number']), 'street': state['street'],
                'seat_to_act': seat, 'players': players, 'action_log': history,
                'your_cards': state['hole_cards'], 'community_cards': state['board'],
                'pot': state['pot'], 'amount_owed': state['to_call'], 'current_bet': max(bets),
                'your_stack': stacks[seat], 'your_bet_this_street': bets[seat],
                'can_check': 'check' in state['legal_actions'],
                'min_raise_to': state['min_raise_to'] or 0,
                'max_raise_to': state['max_raise_to'] if state['max_raise_to'] is not None else 0,
                'big_blind': state['big_blind'], 'small_blind': state['small_blind']}

    def act(self, state):
        global _EQ_TIME_BUDGET
        start = time.perf_counter()
        # Spread what is left of the bank over the hands left (about 1.5 decisions a hand),
        # never above 2.5 ms per equity call.
        left = max(0.0, _BANK_SECONDS * 0.85 - self.spent)
        _EQ_TIME_BUDGET = max(0.0004, min(0.0025, left / max(1, self.hands_left) / 1.5))
        try:
            out = decide(self._view(state, state.get('history') or []))
        except Exception:
            out = None
        self.spent += time.perf_counter() - start
        if not isinstance(out, dict):
            return {'action': 'check'} if 'check' in state['legal_actions'] else {'action': 'fold'}
        action = out.get('action')
        if action == 'raise':
            lo, hi = state['min_raise_to'], state['max_raise_to']
            if lo is None:
                return {'action': 'call'} if state['to_call'] else {'action': 'check'}
            try:
                amount = int(out.get('amount'))
            except (TypeError, ValueError):
                amount = lo
            return {'action': 'raise', 'amount': max(lo, min(hi, amount))}
        if action in ('fold', 'check', 'call', 'all_in'):
            if action == 'fold' and 'check' in state['legal_actions']:
                return {'action': 'check'}
            return {'action': action}
        return {'action': 'check'} if 'check' in state['legal_actions'] else {'action': 'fold'}

    def on_hand_end(self, summary):
        self.hands_left = max(1, self.hands_left - 1)
        history = summary.get('history') or []
        n = len(summary.get('stacks') or []) or len(self._last_players(history))
        players = [{'seat': i, 'bot_id': 'seat%d' % i} for i in range(n)]
        try:
            update_stats({'hand_id': str(summary.get('hand_number')), 'players': players,
                          'action_log': history, 'seat_to_act': self.seat})
        except Exception:
            pass

    @staticmethod
    def _last_players(history):
        seats = [e.get('seat', 0) for e in history if isinstance(e, dict)]
        return range(max(seats) + 1) if seats else range(0)
'''

EDITS = [
    # (old, new, expected count)
    ('try:\n    import eval7\n    _HAVE_EVAL7 = True\nexcept Exception:                              # pragma: no cover\n'
     '    eval7 = None\n    _HAVE_EVAL7 = False\n',
     'try:\n    import eval7\nexcept ImportError:\n    eval7 = _Eval7Shim\n'
     '    EQUITY_BACKEND = "stdlib eval7 shim"\nelse:\n    from importlib.metadata import version\n'
     '    EQUITY_BACKEND = "eval7 " + version("eval7")\n_HAVE_EVAL7 = True\n', 1),
    ('_EQ_TIME_BUDGET = 0.45        # default seconds of wall time for one equity call',
     '_EQ_TIME_BUDGET = 0.0025      # Imperial: 10 ms/decision; the Agent lowers this as the bank drains', 1),
    ('_EQ_MIN_ITERS = 120', '_EQ_MIN_ITERS = 30', 1),
    ('budget = time_budget if time_budget is not None else s_time',
     'budget = time_budget if time_budget is not None else min(s_time, _EQ_TIME_BUDGET)', 1),
    ('time_budget=time_budget or 0.30', 'time_budget=time_budget or _EQ_TIME_BUDGET', 2),
]


def build(source_text):
    text = source_text
    for old, new, count in EDITS:
        found = text.count(old)
        if found != count:
            raise SystemExit('edit anchor found %d times (expected %d): %r' % (found, count, old[:60]))
        text = text.replace(old, new)
    marker = 'import math\nimport random\nimport time\nimport zlib\n'
    if text.count(marker) != 1:
        raise SystemExit('import block not found')
    text = text.replace(marker, marker + SHIM, 1)
    return HEADER + text + ADAPTER


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('source')
    ap.add_argument('-o', '--out', default=str(Path(__file__).with_name('lucas_bot_packaged.py')))
    a = ap.parse_args()
    raw = Path(a.source).read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != EXPECTED_SHA:
        sys.exit('unexpected source SHA-256 %s (expected the pinned file)' % sha)
    out = build(raw.decode('utf-8'))
    Path(a.out).write_text(out, encoding='utf-8')
    print('wrote %s (%d bytes)' % (a.out, len(out.encode('utf-8'))))


if __name__ == '__main__':
    main()
