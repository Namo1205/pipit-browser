"""Sites that need something the web engine in Ubuntu does not have.

Checked with WebKitGTK 2.52: no video calls (WebRTC), no copy protection for films
and music (Widevine), and no passkeys.
"""

CALLS = "Video calls do not work in Pipit"
FILMS = "Protected films and music do not play in Pipit"
_SITES = {
    "meet.google.com": CALLS, "app.zoom.us": CALLS, "teams.microsoft.com": CALLS,
    "teams.live.com": CALLS, "meet.jit.si": CALLS, "whereby.com": CALLS, "webex.com": CALLS,
    "netflix.com": FILMS, "hotstar.com": FILMS, "primevideo.com": FILMS, "disneyplus.com": FILMS,
    "sonyliv.com": FILMS, "zee5.com": FILMS, "hulu.com": FILMS, "max.com": FILMS,
    "hbomax.com": FILMS, "tv.apple.com": FILMS, "music.apple.com": FILMS, "crunchyroll.com": FILMS,
    "open.spotify.com": FILMS, "tidal.com": FILMS, "deezer.com": FILMS, "dazn.com": FILMS,
}


def reason(host):
    """Why this site does not work, or an empty text."""
    parts = host.split(".")
    for start in range(len(parts) - 1):
        text = _SITES.get(".".join(parts[start:]))
        if text:
            return text
    return ""
