"""Take the ads out of YouTube and YouTube Music.

Their ads come from the same place as the videos, so a list of addresses cannot stop them.
But before a video starts, the page is told which ads to play. This removes them from that
message, and the player finds none. uBlock Origin and Brave do the same; what to remove
comes from uBlock Origin's filters (GPL 3): https://github.com/uBlockOrigin/uAssets
"""

from gi.repository import WebKit

SITES = [f"https://{host}/*" for host in (
    "www.youtube.com", "m.youtube.com", "music.youtube.com", "tv.youtube.com",
    "www.youtubekids.com", "www.youtube-nocookie.com")]

# Runs before the page's own scripts and among them, as it has to see what they get. It
# reads nothing else and sends nothing. If YouTube changes its messages, ads come back, but
# videos still play: whatever is not as expected stays as it is.
CODE = """
(() => {
    const ADS = ['adPlacements', 'adSlots', 'playerAds'];
    const isObject = value => value !== null && typeof value === 'object';
    const fromPlayer = answer => {
        if (isObject(answer))
            for (const name of ADS)
                if (name in answer)
                    delete answer[name];
    };
    const fromShorts = list => {
        if (Array.isArray(list?.entries))
            list.entries = list.entries.filter(
                entry => !entry?.command?.reelWatchEndpoint?.adClientParams?.isAd);
    };
    const clean = data => {
        try {
            if (isObject(data)) {
                for (const part of Array.isArray(data) ? data : [data]) {
                    fromPlayer(part);
                    fromPlayer(part?.playerResponse);
                }
                fromPlayer(data.endpoint?.watchEndpoint?.unserializedPrefetchData?.playerResponse);
                fromShorts(data);
                fromShorts(data.reelWatchSequenceResponse);
            }
        } catch {}  // Read-only: leave it
        return data;
    };

    // The three ways to get data: as text, with fetch and with XMLHttpRequest
    JSON.parse = new Proxy(JSON.parse, {
        apply: (parse, self, given) => clean(Reflect.apply(parse, self, given))});
    Response.prototype.json = new Proxy(Response.prototype.json, {
        apply: (json, self, given) => Reflect.apply(json, self, given).then(clean)});
    const answer = Object.getOwnPropertyDescriptor(XMLHttpRequest.prototype, 'response');
    Object.defineProperty(XMLHttpRequest.prototype, 'response', {...answer,
        get: new Proxy(answer.get, {
            apply: (get, self, given) => clean(Reflect.apply(get, self, given))})});

    // The first video's data is part of the page
    let first;
    Object.defineProperty(window, 'ytInitialPlayerResponse', {
        configurable: true, enumerable: true,
        get: () => first, set: value => { first = clean(value); }});
})();
"""
_script = None


def follow(content, on):
    """Add the script to a view's content manager that does not have it, or remove it."""
    global _script
    if _script is None:
        _script = WebKit.UserScript.new(CODE, WebKit.UserContentInjectedFrames.ALL_FRAMES,
                                        WebKit.UserScriptInjectionTime.START, SITES, None)
    content.add_script(_script) if on else content.remove_script(_script)
