"""The order of tabs: pinned ones come first, and those of a group stay together."""

COLOURS = 6  # Number of tints in style.css


class Group:
    def __init__(self, name="", colour=0, folded=False):
        self.name, self.colour, self.folded = name, colour % COLOURS, folded


class Order:
    """A list of tabs. They need the attributes `pinned` and `group` (a Group or None)."""

    def __init__(self):
        self._tabs = []

    def __iter__(self):
        return iter(list(self._tabs))

    def __len__(self):
        return len(self._tabs)

    def __contains__(self, tab):
        return tab in self._tabs

    def __getitem__(self, number):
        return self._tabs[number]

    def index(self, tab):
        return self._tabs.index(tab)

    def groups(self):
        """In the order in which they appear."""
        return list(dict.fromkeys(tab.group for tab in self._tabs if tab.group))

    def members(self, group):
        return [tab for tab in self._tabs if tab.group is group]

    def shown(self):
        """All but those in a folded group."""
        return [tab for tab in self._tabs if not (tab.group and tab.group.folded)]

    def _pinned(self):
        return sum(tab.pinned for tab in self._tabs)

    def add(self, tab, after=None):
        """At the end, or behind another tab and in its group."""
        if after not in self._tabs:
            self._tabs.append(tab)
            return
        if not after.pinned:
            tab.group = after.group
        self._tabs.insert(max(self.index(after) + 1, self._pinned()), tab)

    def remove(self, tab):
        self._tabs.remove(tab)

    def move(self, tab, before=None):
        """In front of another tab, or to the end. Between two tabs of a group it joins them."""
        if tab is before:
            return
        self._tabs.remove(tab)
        spot = self.index(before) if before in self._tabs else len(self._tabs)
        spot = min(spot, self._pinned()) if tab.pinned else max(spot, self._pinned())
        left = self._tabs[spot - 1].group if spot else None
        right = self._tabs[spot].group if spot < len(self._tabs) else None
        if left and left is right:
            tab.group = left
        elif tab.group not in (left, right) and self.members(tab.group):
            tab.group = None  # Taken away from the others of its group
        self._tabs.insert(spot, tab)

    def move_group(self, group, before=None):
        """The whole group in front of a tab, but never into another group."""
        moving = self.members(group)
        if before in moving:
            return
        rest = [tab for tab in self._tabs if tab.group is not group]
        if before is not None and before.group:
            before = next(tab for tab in rest if tab.group is before.group)
        spot = rest.index(before) if before in rest else len(rest)
        spot = max(spot, sum(tab.pinned for tab in rest))
        self._tabs = rest[:spot] + moving + rest[spot:]

    def join(self, tabs, group):
        """Put tabs in a group, behind those already in it or where the first of them is."""
        tabs = [tab for tab in self._tabs if tab in tabs and tab.group is not group]
        if not tabs:
            return
        present = self.members(group)
        anchor = present[-1] if present else None
        first = self.index(tabs[0])
        for tab in tabs:
            tab.pinned, tab.group = False, group
        rest = [tab for tab in self._tabs if tab not in tabs]
        if anchor:
            spot = rest.index(anchor) + 1
        else:
            spot = sum(tab in rest for tab in self._tabs[:first])
            inside = rest[spot].group if spot < len(rest) else None
            while inside and spot and rest[spot - 1].group is inside:
                spot -= 1  # Not into the middle of another group
            spot = max(spot, sum(tab.pinned for tab in rest))
        self._tabs = rest[:spot] + tabs + rest[spot:]

    def leave(self, tab):
        """Out of its group, to the place behind it."""
        members = self.members(tab.group)
        if tab.group and members[-1] is not tab:
            self._tabs.remove(tab)
            self._tabs.insert(self.index(members[-1]) + 1, tab)
        tab.group = None

    def follow(self, tab, leader):
        """Right behind another tab, in the same group."""
        self._tabs.remove(tab)
        tab.pinned, tab.group = leader.pinned, leader.group
        self._tabs.insert(self.index(leader) + 1, tab)

    def pin(self, tab, pinned):
        self.leave(tab)
        self._tabs.remove(tab)
        tab.pinned = False
        self._tabs.insert(self._pinned(), tab)
        tab.pinned = pinned
