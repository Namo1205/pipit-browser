"""What Pipit adds to the menu that WebKit shows for a right-click on a page."""

from urllib.parse import unquote

from gi.repository import Gio, WebKit

from ..core import address
from ..tabs.tab import WEB_SCHEMES
from .share import text_link

MOST_PROFILES = 3


def extend(tab, menu, target):
    window, tools = tab.browser, tab.browser.tools
    stock = WebKit.ContextMenuAction
    made = []

    def item(text, run):
        # Two entries with the same name would do the same thing.
        action = Gio.SimpleAction.new(f"pipit{len(made)}", None)
        action.connect("activate", lambda *_: run())
        made.append(action)
        return WebKit.ContextMenuItem.new_from_gaction(action, text, None)

    def replace(wanted, items):
        """Put these in the place of one of WebKit's own."""
        for place, known in enumerate(menu.get_items()):
            if known.get_stock_action() == wanted:
                menu.remove(known)
                for offset, new in enumerate(items):
                    menu.insert(new, place + offset)
                return

    def add(*items):
        menu.append(WebKit.ContextMenuItem.new_separator())
        for new in items:
            menu.append(new)

    link = target.get_link_uri() if target.context_is_link() else ""
    image = target.get_image_uri() if target.context_is_image() else ""
    media = target.context_is_media()
    if link[:7].lower() == "mailto:":
        whom = "".join(filter(str.isprintable, unquote(link[7:].partition("?")[0])))
        replace(stock.OPEN_LINK_IN_NEW_WINDOW, [
            item("Write an Email", lambda: window.write_mail(link))])
        replace(stock.OPEN_LINK, [])
        replace(stock.DOWNLOAD_LINK_TO_DISK, [])
        replace(stock.COPY_LINK_TO_CLIPBOARD, [item(
            "Copy Email Address", lambda: window.copy(whom, "The address was copied"))])
    elif link:
        title = target.get_link_label() or target.get_link_title() or link
        items = [item("Open Link in New Tab",
                      lambda: window.open_tab(link, background=True, after=tab))] \
            if link.partition(":")[0].lower() in WEB_SCHEMES else []
        if address.host_of(link):
            items += [item("Open Link Beside This Page", lambda: window.open_beside(link, tab)),
                      item("Open Link in Private Window", lambda: window.open_private(link)),
                      *(item(f"Open Link as {about['name'].replace('_', '__')}",
                             lambda other=about["id"]: window.open_as(other, link))
                        for about in window.other_profiles()[:MOST_PROFILES])]
            if not window.profile.guest:
                items.append(item("Read Link Later", lambda: window.read_link_later(link, title)))
            items.append(item("Share Link…", lambda: tools.share_link(link, title)))
        replace(stock.OPEN_LINK_IN_NEW_WINDOW, items)
        clean = address.without_tracking(link)
        if clean != link:
            replace(stock.COPY_LINK_TO_CLIPBOARD, [
                item("Copy Link Address", lambda: window.copy(link, "The link was copied")),
                item("Copy Link Without Tracking", lambda: window.copy(
                    clean, "Copied without the parts that track you"))])
    if image:
        replace(stock.OPEN_IMAGE_IN_NEW_WINDOW, [item(
            "Open Image in New Tab", lambda: window.open_tab(image, after=tab))])
        if address.host_of(image):
            add(item("Search With This Image on Google", lambda: tools.search_image(image)))
    if media:
        add(item("Show in the Small Window", tools.mini_player),
            item("Save This Moment as a Picture",
                 lambda: tools.video_picture(target.get_media_uri() or "")))
    if target.context_is_selection():
        menu.insert(item("Search for Selected Text",
                         lambda: tools.with_selection(lambda text: window.search(text[:500]))), 0)
        if not target.context_is_editable():
            add(item("Read Aloud", tools.read_aloud),
                item("Translate With Google", lambda: tools.with_selection(tools.translate_text)))
            # Newer versions of WebKit have this themselves.
            if address.host_of(tab.uri) and not any(
                    "Highlight" in (known.get_title() or "") for known in menu.get_items()):
                menu.append(item("Copy Link to This Text", lambda: tools.with_selection(
                    lambda text: window.copy(text_link(tab.uri, text), "The link was copied"))))
    elif not (link or image or media or target.context_is_editable()):
        actions = [("Read Later", "read-later"), ("Share…", "share"), ("Print…", "print"),
                   ("Save Page…", "save-page"), ("View Source", "source")]
        add(*(item(text, lambda name=name: window.activate_action(f"win.{name}", None))
              for text, name in actions if window.lookup_action(name).get_enabled()))
