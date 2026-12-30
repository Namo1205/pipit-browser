"""Rules for choosing which tabs to suspend. No GTK here."""

from pathlib import Path

POWER = "/sys/class/power_supply"


def choose(tabs, now, idle_seconds, low_memory, keep=None, minimum_idle=30, settle=60):
    """Return the tabs to suspend.

    `tabs` is a list of (tab, last_viewed, eligible). Normally that is every
    eligible tab idle for long enough. When memory is low, the least recently
    viewed one is added even if its time is not up. `idle_seconds` of None
    turns the timer off. `keep` is how many background tabs may stay awake: the
    least recently viewed beyond that go once idle for `settle` seconds.
    """
    ready = sorted(((seen, index, tab) for index, (tab, seen, ok) in enumerate(tabs) if ok),
                   key=lambda entry: entry[:2])
    chosen = [tab for seen, _, tab in ready
              if idle_seconds is not None and now - seen >= idle_seconds]
    if keep is not None:
        extra = len(tabs) - len(chosen) - keep
        for seen, _, tab in ready:
            if extra <= 0:
                break
            if tab not in chosen and now - seen >= settle:
                chosen.append(tab)
                extra -= 1
    if low_memory and not chosen and ready and now - ready[0][0] >= minimum_idle:
        chosen.append(ready[0][2])
    return chosen


def memory_is_low(meminfo, fraction=0.08):
    """True when MemAvailable is under `fraction` of MemTotal."""
    values = {}
    for line in meminfo.splitlines():
        name, _, rest = line.partition(":")
        if name in ("MemTotal", "MemAvailable"):
            values[name] = int(rest.split()[0])
    if len(values) < 2 or not values["MemTotal"]:
        return False
    return values["MemAvailable"] < values["MemTotal"] * fraction


def on_battery(folder=POWER):
    """True if there is a plug for this computer and it gives no power."""
    states = []
    for path in Path(folder).glob("*/online"):
        try:
            kind = (path.parent / "type").read_text(encoding="ascii").strip()
            if kind in ("Mains", "USB"):
                states.append(path.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            pass
    return bool(states) and not any(state in ("1", "2") for state in states)


def idle_minutes(usual, saving):
    """On battery tabs go to sleep in a third of the time, but not under two minutes."""
    return max(usual / 3, min(usual, 2)) if saving else usual
