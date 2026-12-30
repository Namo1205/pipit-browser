"""Suggestions from the search engine. Only used if the user turned them on in Settings."""

import json
from urllib.parse import quote_plus

import gi

gi.require_version("Soup", "3.0")
from gi.repository import Gio, GLib, Soup  # noqa: E402

# They all answer ["text", ["suggestion", …], …].
SOURCES = {
    "DuckDuckGo": "https://duckduckgo.com/ac/?type=list&q=",
    "Google": "https://suggestqueries.google.com/complete/search?client=firefox&q=",
    "Brave Search": "https://search.brave.com/api/suggest?q=",
    "Ecosia": "https://ac.ecosia.org/autocomplete?type=list&q=",
    "Wikipedia": "https://en.wikipedia.org/w/api.php?action=opensearch&search=",
}


def read(data):
    """The suggestions in an answer; none if it is something else."""
    try:
        found = json.loads(bytes(data))[1]
        return [text for text in found if isinstance(text, str)][:8]
    except (ValueError, IndexError, KeyError, TypeError):
        return []


class OnlineSuggestions:
    def __init__(self):
        # Without cookies, so that the engine cannot tell who asks.
        self._session = Soup.Session(timeout=5, user_agent="Mozilla/5.0")
        self._cancel = None

    def cancel(self):
        if self._cancel:
            self._cancel.cancel()

    def ask(self, engine, text, done):
        source = SOURCES.get(engine)
        if not source:
            return
        self.cancel()
        self._cancel = Gio.Cancellable()

        def answered(session, result):
            try:
                done(read(session.send_and_read_finish(result).get_data()))
            except GLib.Error:
                pass  # Cancelled, or no connection

        self._session.send_and_read_async(
            Soup.Message.new("GET", source + quote_plus(text[:200])), GLib.PRIORITY_DEFAULT,
            self._cancel, answered)
