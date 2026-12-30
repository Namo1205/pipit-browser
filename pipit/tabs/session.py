"""Describe the tabs of a window, to save them and to open them again."""

from ..core.tab_order import Group


def describe(manager):
    """{"tabs": [{"url", "title", "pinned", "group"}], "groups": […], "current": number,
    "name": the window's own}."""
    groups = manager.order.groups()
    tabs = [tab for tab in manager.all() if tab.uri]
    return {
        "tabs": [{"url": tab.uri, "title": tab.title, "pinned": tab.pinned,
                  "group": groups.index(tab.group) if tab.group else None} for tab in tabs],
        "groups": [{"name": g.name, "colour": g.colour, "folded": g.folded} for g in groups],
        "current": tabs.index(manager.current) if manager.current in tabs else 0,
        "name": manager.browser.own_name}


def _checked(description):
    """The usable part of what was stored."""
    tabs = [tab for tab in description.get("tabs") or ()
            if isinstance(tab, dict) and isinstance(tab.get("url"), str) and tab["url"]]
    groups = [Group(str(g.get("name") or ""),
                    g["colour"] if isinstance(g.get("colour"), int) else 0,
                    g.get("folded") is True)
              for g in description.get("groups") or () if isinstance(g, dict)]
    return tabs, groups


def restore(manager, description):
    """Open the tabs asleep, except for the one that was in front."""
    tabs, groups = _checked(description)
    manager.browser.own_name = str(description.get("name") or "")[:40]
    opened = []
    for about in tabs:
        tab = manager.open(asleep=(about["url"], str(about.get("title") or about["url"])),
                           background=True, wait=True)
        opened.append(tab)
        number = about.get("group")
        if about.get("pinned") is True:
            manager.pin(tab, True)
        elif isinstance(number, int) and 0 <= number < len(groups):
            manager.group([tab], groups[number])
    current = description.get("current")
    if opened:
        manager.show(opened[current] if isinstance(current, int) and 0 <= current < len(opened)
                     else opened[0])
    return opened
