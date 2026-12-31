"""The only place web views are created."""

from gi.module import get_introspection_module
from gi.repository import WebKit

from ..core import scripts
from . import graphics, login_forms, site_fixes

EDIT_MESSAGE = "pipitEdited"
PASSWORD_MESSAGE = "pipitPassword"
LANGUAGE_MESSAGE = "pipitLanguage"

# Tells the browser when the user has typed into a page, so that the tab is not
# suspended, and when a password field is selected. It never sends what was
# typed. Runs in its own script world, out of reach of the page.
_EDIT_SCRIPT = """
addEventListener('input', event => {
    if (event.isTrusted)
        webkit.messageHandlers.%s.postMessage(true);
}, true);
if (location.protocol === 'webkit-pdfjs-viewer:')  // Marks and drawings in a PDF
    for (const kind of ['pointerup', 'keyup'])
        addEventListener(kind, () => setTimeout(() => {
            if (document.querySelector('.annotationEditorLayer > *, .canvasWrapper > svg'))
                webkit.messageHandlers.%s.postMessage(true);
        }, 300), true);
addEventListener('click', event => {  // For Tab._on_policy, which cannot see this
    const link = event.isTrusted && event.target.closest?.('a[rel~=opener i]');
    if (link)
        webkit.messageHandlers.%s.postMessage('opener');
}, true);
addEventListener('focusin', event => {
    const field = event.composedPath()[0];
    if (field instanceof HTMLInputElement && field.type === 'password')
        webkit.messageHandlers.%s.postMessage(true);
}, true);
""" % (EDIT_MESSAGE, EDIT_MESSAGE, EDIT_MESSAGE, PASSWORD_MESSAGE)
# The language a page says it is in, for the button to translate it.
_LANGUAGE_SCRIPT = f"""
if (document.documentElement.lang)
    webkit.messageHandlers.{LANGUAGE_MESSAGE}.postMessage(document.documentElement.lang);
"""
# For working with the keyboard: a strong line around what has it.
_OUTLINE = """
:focus-visible { outline: 3px solid #d9480f !important; outline-offset: 2px !important; }
"""
_WORLD = "pipit"

# What scripts written for Tampermonkey and similar expect. They run in a world of
# their own, which shares the page's contents but not its variables.
_SCRIPT_WORLD = "pipitScripts"
_SCRIPT_TOOLS = """
const GM_addStyle = css => {
    const style = document.createElement('style');
    style.textContent = css;
    (document.head || document.documentElement).append(style);
    return style;
};
const GM_getValue = (key, usual) => {
    const text = localStorage.getItem('pipit-script-' + key);
    return text === null ? usual : JSON.parse(text);
};
const GM_setValue = (key, value) =>
    localStorage.setItem('pipit-script-' + key, JSON.stringify(value));
const GM_deleteValue = key => localStorage.removeItem('pipit-script-' + key);
const GM_openInTab = address => window.open(address, '_blank');
const GM = {addStyle: GM_addStyle, getValue: async (...a) => GM_getValue(...a),
            setValue: async (...a) => GM_setValue(...a), deleteValue: async a => GM_deleteValue(a)};
const unsafeWindow = window;
"""
_AUTOPLAY = {"allow": WebKit.AutoplayPolicy.ALLOW,
             "silent": WebKit.AutoplayPolicy.ALLOW_WITHOUT_SOUND,
             "never": WebKit.AutoplayPolicy.DENY}


def dress(engine, content):
    """Give a page Pipit's scripts and the user's own scripts and styles."""
    content.remove_all_scripts()
    content.remove_all_style_sheets()
    start, every = WebKit.UserScriptInjectionTime.START, WebKit.UserContentInjectedFrames.ALL_FRAMES
    top = WebKit.UserContentInjectedFrames.TOP_FRAME
    content.add_script(WebKit.UserScript.new_for_world(
        _EDIT_SCRIPT, every, start, _WORLD, None, None))
    content.add_script(WebKit.UserScript.new_for_world(
        login_forms.WATCH, top, start, _WORLD, None, None))
    content.add_script(WebKit.UserScript.new_for_world(
        _LANGUAGE_SCRIPT, top, WebKit.UserScriptInjectionTime.END, _WORLD, None, None))
    for code, frames, sites in site_fixes.FIXES:
        content.add_script(WebKit.UserScript.new(code, frames, start, sites, None))
    if engine.settings["focus_outline"]:
        content.add_style_sheet(WebKit.UserStyleSheet.new(
            _OUTLINE, every, WebKit.UserStyleLevel.USER, None, None))
    for item in engine.scripts.all():
        if not item["on"] or not item["sites"]:
            continue
        sites = None if scripts.EVERYWHERE in item["sites"] else item["sites"]
        if item["kind"] == "style":
            content.add_style_sheet(WebKit.UserStyleSheet.new(
                scripts.plain_css(item["code"]), every, WebKit.UserStyleLevel.USER, sites, None))
            continue
        said = scripts.about(item["code"])
        when = start if said["run-at"] == "document-start" else WebKit.UserScriptInjectionTime.END
        if said["grant"]:
            content.add_script(WebKit.UserScript.new_for_world(
                f"(() => {{{_SCRIPT_TOOLS}\n{item['code']}\n}})();", top, when, _SCRIPT_WORLD,
                sites, None))
        else:
            content.add_script(WebKit.UserScript.new(
                f"(() => {{{item['code']}\n}})();", top, when, sites, None))


def has_spare_reference(view):
    """Ask while WebKit says that a pop-up is ready, before anything else holds its view.

    Python gave the view to WebKit with a reference that nobody ever lets go of, and that
    kept every pop-up in memory. Besides it there are Python's own and that of the signal.
    """
    return view.ref_count == 3 and not view.get_parent()


def drop_reference(view):
    get_introspection_module("GObject").Object.unref(view)


def create(engine, related=None):
    """Return a new web view. `related` is the view that opened it, if any."""
    wanted = engine.settings
    settings = WebKit.Settings(
        enable_page_cache=False,
        enable_smooth_scrolling=False,
        enable_back_forward_navigation_gestures=wanted["swipe_back"],
        # Pop-ups nobody asked for are stopped in tabs/tab.py, which can say so.
        javascript_can_open_windows_automatically=True,
        default_font_size=wanted["font_size"],
        minimum_font_size=wanted["minimum_font_size"],
        enable_caret_browsing=engine.caret,
    )
    if wanted["font_family"]:
        settings.set_default_font_family(wanted["font_family"])
    if graphics.saves_memory:
        settings.set_hardware_acceleration_policy(WebKit.HardwareAccelerationPolicy.NEVER)

    content = WebKit.UserContentManager()
    for message in (EDIT_MESSAGE, PASSWORD_MESSAGE, LANGUAGE_MESSAGE, login_forms.MESSAGE):
        content.register_script_message_handler(message, _WORLD)
    dress(engine, content)

    properties = {"settings": settings, "user_content_manager": content,
                  "website_policies": WebKit.WebsitePolicies(
                      autoplay=_AUTOPLAY[wanted["autoplay"]]),
                  "hexpand": True, "vexpand": True}
    if related:
        properties["related_view"] = related
    else:
        properties["web_context"] = engine.context
        properties["network_session"] = engine.session
    return WebKit.WebView(**properties)
