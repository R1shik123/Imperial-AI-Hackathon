"""Alternate tight and loose-aggressive play in the same seat."""

from lag import Agent as LooseAggressive
from nit import Agent as Nit


class Agent:
    def on_table_start(self, info):
        self.gears = (Nit(), LooseAggressive())
        for gear in self.gears:
            gear.on_table_start(info)

    def act(self, state):
        index = ((state['hand_number'] - 1) // 200) % len(self.gears)
        return self.gears[index].act(state)
