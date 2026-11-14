"""Parameterised field opponent. Each field/*.py file sets P and subclasses."""
import random
from _lib import info, act_raise, passive, call


class Persona:
    P = {}

    def __init__(self):
        self.rng = random.Random()

    def on_table_start(self, info):
        self.rng.seed(1717 + info['seat'])

    def act(self, s):
        P, r = self.P, self.rng
        pre, cat, draw, _ = info(s)
        bb, pot, tc = s["big_blind"], s["pot"], s["to_call"]
        if s["street"] == "preflop":
            facing_raise = s["raises_this_street"] > 0
            if pre >= P["shove"] and r.random() < P.get("shove_p", 1):
                return {"action": "all_in"}
            if not facing_raise:
                if pre >= P["open"]:
                    return act_raise(s, P["open_size"] * bb)
                if pre >= P["limp"]:
                    return call(s)
                return passive(s)
            if pre >= P["three"]:
                return act_raise(s, max(bets for bets in s["bets"]) * P["three_size"])
            if pre >= P["callr"] and tc <= P["call_max"] * bb:
                return call(s)
            return passive(s)
        # postflop
        strong = cat >= P["value"]
        if tc == 0:
            if strong:
                return act_raise(s, P["bet_frac"] * pot * (P.get("escalate", 1) ** (len(s["board"]) - 3)))
            if (draw or r.random() < P["bluff"]):
                return act_raise(s, P["bluff_frac"] * pot)
            return {"action": "check"}
        if cat >= P["raise_cat"]:
            return act_raise(s, tc * 3 + max(s["bets"]))
        frac = tc / max(1, pot - tc)
        if cat >= P["call_cat"] or (draw and frac < 0.6) or r.random() < P["hero"]:
            return call(s)
        return {"action": "fold"}
