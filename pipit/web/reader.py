"""Reading view: the article on its own, without menus, scripts or clutter."""

import html
import json
import re

WORLD = "pipit"

# Runs apart from the page. It builds new HTML from an allow-list of tags, so
# nothing active from the page can come along.
SCRIPT = r"""
(() => {
    const blocks = {P: 'p', H1: 'h2', H2: 'h2', H3: 'h3', H4: 'h4', UL: 'ul', OL: 'ol', LI: 'li',
                    BLOCKQUOTE: 'blockquote', PRE: 'pre', FIGCAPTION: 'small'};
    const inline = {B: 'b', STRONG: 'b', EM: 'i', I: 'i', CODE: 'code', SUB: 'sub', SUP: 'sup'};
    const skip = 'script,style,noscript,nav,aside,footer,form,button,select,textarea,iframe,svg,' +
        'video,audio,template,table,[hidden],[aria-hidden=true],[role=navigation],' +
        '[role=complementary],.mw-editsection,.reference,.navbox,.hatnote,.reflist';
    const escape = text => text.replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`);

    const scores = new Map();
    for (const p of document.querySelectorAll('p')) {
        const length = p.innerText.trim().length;
        if (length < 60 || p.closest(skip)) continue;
        let node = p.parentElement;
        for (const share of [1, 0.6, 0.3]) {
            if (!node || node === document.body) break;
            scores.set(node, (scores.get(node) || 0) + length * share);
            node = node.parentElement;
        }
    }
    let best = null, most = 0;
    for (const [node, score] of scores) if (score > most) { best = node; most = score; }
    if (!best || best.innerText.length < 900) return '';

    const write = node => {
        if (node.nodeType === Node.TEXT_NODE) return escape(node.data);
        if (node.nodeType !== Node.ELEMENT_NODE || node.matches(skip)) return '';
        if (node.checkVisibility && !node.checkVisibility()) return '';
        if (node.tagName === 'BR') return '<br>';
        if (node.tagName === 'IMG')
            return node.naturalWidth > 200 && node.currentSrc.startsWith('https://')
                ? `<img src="${escape(node.currentSrc)}" alt="${escape(node.alt)}">` : '';
        const inside = [...node.childNodes].map(write).join('');
        if (node.tagName === 'A' && /^https?:/.test(node.href) && inside.trim())
            return `<a href="${escape(node.href)}">${inside}</a>`;
        const tag = blocks[node.tagName] || inline[node.tagName];
        return tag ? (inside.trim() ? `<${tag}>${inside}</${tag}>` : '') : inside;
    };
    const heading = document.querySelector('h1');
    const title = heading && heading.innerText.trim() || document.title;
    return JSON.stringify({title, body: write(best)});
})()
"""

_POLICY = """<meta charset="utf-8"><meta http-equiv="Content-Security-Policy"
 content="default-src 'none'; img-src https:; style-src 'unsafe-inline'">"""
_GROUNDS = {  # Background, text, links
    "light": ("#fbfaf7", "#22292f", "#1f6f8b"),
    "sepia": ("#f4ecd8", "#43392b", "#8a4b2a"),
    "dark": ("#1c2125", "#e0e6ea", "#6fbcd6"),
}
_PAGE = """<!DOCTYPE html><html style="{look}"><head>{policy}<title>{title}</title><style>
body {{ background: var(--ground); color: var(--text); margin: 0;
        font: var(--size)/var(--space) var(--font); }}
main {{ max-width: 38em; margin: 0 auto; padding: 48px 24px 96px; }}
h1 {{ font-size: 1.9em; line-height: 1.2; }} h2, h3, h4 {{ line-height: 1.3; margin-top: 1.8em; }}
a {{ color: var(--link); }} img {{ max-width: 100%; height: auto; border-radius: 8px; }}
pre {{ overflow-x: auto; font-size: .8em; }} blockquote {{ margin: 1em 0; padding-left: 1em;
border-left: 3px solid var(--link); }} small {{ display: block; opacity: .75; }}
</style></head><body><main><h1>{title}</h1>{body}</main></body></html>"""

_SOURCE = """<!DOCTYPE html><html><head>{policy}<title>Source of {uri}</title><style>
body {{ background: {background}; color: {text}; margin: 0; }}
pre {{ font: 13px/1.5 monospace; margin: 0; padding: 12px; white-space: pre; tab-size: 4; }}
div {{ display: flex; }} .n {{ text-align: right; opacity: .45; user-select: none; }}
b {{ color: {link}; font-weight: normal; }} i {{ opacity: .55; }}
q {{ color: {quoted}; quotes: none; }}
</style></head><body><div><pre class="n">{numbers}</pre><pre>{body}</pre></div></body></html>"""
_TAG = re.compile(r"<!--.*?-->|</?[a-zA-Z][^<>]*>", re.DOTALL)
_INSIDE = re.compile(r"""^</?[\w:-]+|"[^"]*"|'[^']*'|/?>$""")


def _look(settings, dark):
    """What the user chose, as CSS variables."""
    ground, text, link = _GROUNDS.get(settings["reading_ground"],
                                      _GROUNDS["dark" if dark else "light"])
    return {"--ground": ground, "--text": text, "--link": link,
            "--size": f"{settings['reading_size']}px", "--font": settings["reading_font"],
            "--space": f"{settings['reading_space'] / 100:.2f}"}


def build(result, settings, dark):
    """The reading page for the script's result, or '' if there is no article."""
    if not result:
        return ""
    article = json.loads(result)
    look = "; ".join(f"{name}: {value}" for name, value in _look(settings, dark).items())
    return _PAGE.format(policy=_POLICY, title=html.escape(article["title"]), body=article["body"],
                        look=look)


def restyle(settings, dark):
    """A script that gives an open reading page the look chosen now."""
    return (f"for (const [name, value] of Object.entries({json.dumps(_look(settings, dark))}))"
            " document.documentElement.style.setProperty(name, value);")


def source_page(source, uri, dark):
    """The text a page was made from, with colours and line numbers."""
    def part(match):
        found = match.group()
        name = "q" if found[0] in "\"'" else "b"
        return f"<{name}>{html.escape(found)}</{name}>"

    def paint(tag):
        if tag.startswith("<!--"):
            return f"<i>{html.escape(tag)}</i>"
        pieces, last = [], 0
        for match in _INSIDE.finditer(tag):
            pieces += [html.escape(tag[last:match.start()]), part(match)]
            last = match.end()
        return "".join(pieces) + html.escape(tag[last:])

    pieces, last = [], 0
    for match in _TAG.finditer(source):
        pieces += [html.escape(source[last:match.start()]), paint(match.group())]
        last = match.end()
    pieces.append(html.escape(source[last:]))
    background, text, link = _GROUNDS["dark" if dark else "light"]
    return _SOURCE.format(
        policy=_POLICY, uri=html.escape(uri), background=background, text=text, link=link,
        quoted="#a5d6a7" if dark else "#2f6b3c", body="".join(pieces),
        numbers="\n".join(map(str, range(1, source.count("\n") + 2))))
