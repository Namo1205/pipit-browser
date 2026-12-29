"""The only place web views are created."""

from gi.repository import WebKit

from . import login_forms

EDIT_MESSAGE = "pipitEdited"
PASSWORD_MESSAGE = "pipitPassword"

# Tells the browser when the user has typed into a page, so that the tab is not
# suspended, and when a password field is selected. It never sends what was
# typed. Runs in its own script world, out of reach of the page.
_EDIT_SCRIPT = """
addEventListener('input', event => {
    if (event.isTrusted)
        webkit.messageHandlers.%s.postMessage(true);
}, true);
addEventListener('focusin', event => {
    const field = event.composedPath()[0];
    if (field instanceof HTMLInputElement && field.type === 'password')
        webkit.messageHandlers.%s.postMessage(true);
}, true);
""" % (EDIT_MESSAGE, PASSWORD_MESSAGE)
_WORLD = "pipit"


def create(engine, related=None):
    """Return a new web view. `related` is the view that opened it, if any."""
    settings = WebKit.Settings(
        enable_page_cache=False,
        enable_smooth_scrolling=False,
        enable_back_forward_navigation_gestures=False,
        javascript_can_open_windows_automatically=False,
    )
    if engine.settings["low_memory_graphics"]:
        settings.set_hardware_acceleration_policy(WebKit.HardwareAccelerationPolicy.NEVER)

    content = WebKit.UserContentManager()
    for message in (EDIT_MESSAGE, PASSWORD_MESSAGE, login_forms.MESSAGE):
        content.register_script_message_handler(message, _WORLD)
    content.add_script(WebKit.UserScript.new_for_world(
        _EDIT_SCRIPT, WebKit.UserContentInjectedFrames.ALL_FRAMES,
        WebKit.UserScriptInjectionTime.START, _WORLD, None, None))
    content.add_script(WebKit.UserScript.new_for_world(
        login_forms.WATCH, WebKit.UserContentInjectedFrames.TOP_FRAME,
        WebKit.UserScriptInjectionTime.START, _WORLD, None, None))

    properties = {"settings": settings, "user_content_manager": content,
                  "hexpand": True, "vexpand": True}
    if related:
        properties["related_view"] = related
    else:
        properties["web_context"] = engine.context
        properties["network_session"] = engine.session
    return WebKit.WebView(**properties)
