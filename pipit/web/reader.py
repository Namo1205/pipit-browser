"""Reading view: the article on its own, without menus, scripts or clutter."""

import html
import json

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

_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy"
 content="default-src 'none'; img-src https:; style-src 'unsafe-inline'">
<title>{title}</title><style>
body {{ background: {background}; color: {text}; font: 19px/1.65 serif; margin: 0; }}
main {{ max-width: 38em; margin: 0 auto; padding: 48px 24px 96px; }}
h1 {{ font-size: 1.9em; line-height: 1.2; }} h2, h3, h4 {{ line-height: 1.3; margin-top: 1.8em; }}
a {{ color: {link}; }} img {{ max-width: 100%; height: auto; border-radius: 8px; }}
pre {{ overflow-x: auto; font-size: .8em; }} blockquote {{ margin: 1em 0; padding-left: 1em;
border-left: 3px solid {link}; }} small {{ display: block; opacity: .75; }}
</style></head><body><main><h1>{title}</h1>{body}</main></body></html>"""


def build(result, dark):
    """The reading page for the script's result, or '' if there is no article."""
    if not result:
        return ""
    article = json.loads(result)
    background, text, link = (("#1c2125", "#e0e6ea", "#6fbcd6") if dark else
                              ("#fbfaf7", "#22292f", "#1f6f8b"))
    return _PAGE.format(title=html.escape(article["title"]), body=article["body"],
                        background=background, text=text, link=link)
