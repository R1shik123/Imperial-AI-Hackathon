BL_A, BL_B = 1.5, 8.5          # Beta prior: P(shown hand weak | multi-street big line), mean 0.15
BL_C, BL_CAP = 0.035, 0.12      # equity margin per big-bet street; hard cap
BL_TIER, BL_FRAC = 0.75, 0.5    # hero made_tier gate; 'big' = raise increment >= 0.5 x pot faced
STREET = {'preflop': 0, 'flop': 1, 'turn': 2, 'river': 3}


def big_streets(history, seat, bb):
    """Postflop streets on which `seat` bet/raised by >= BL_FRAC of the pot it faced."""
    pot = street = level = 0
    bets, out = {}, set()
    for e in history:
        s = STREET[e['street']]
        if s != street:
            street, bets, level = s, {}, 0
        who, act, amt = e['seat'], e['action'], e['amount']
        have = bets.get(who, 0)
        add = amt - have if act in ('raise', 'small_blind', 'big_blind') else amt if act == 'call' else 0
        if act == 'raise' and street and amt - level >= BL_FRAC * max(bb, pot + level - have) and who == seat:
            out.add(street)
        bets[who] = have + add
        pot += add
        level = max(level, bets[who])
    return out


def bigline_margin(streets, current, shows, weak, hero_tier):
    """Extra call margin vs a multi-street big line; 0 unless the current street is big too."""
    if current not in streets or len(streets) < 2 or hero_tier >= BL_TIER:
        return 0.0
    bluff = (weak + BL_A) / (shows + BL_A + BL_B)
    return max(0.0, min(BL_CAP, BL_C * len(streets) * (1.0 - 2.0 * bluff)))
