"""Notice logins typed into a page, and fill them in when the user asks.

Everything runs in a script world the page cannot reach, and only in the page
itself: never in frames, where an advertisement could imitate a login form.
"""

import json

from gi.repository import GLib

from .detail_forms import PURPOSE
from .reader import WORLD

MESSAGE = "pipitLogin"

_COMMON = """
const shown = field => field.isConnected && !field.disabled && field.getClientRects().length > 0
    && getComputedStyle(field).visibility === 'visible';
const TEXT = ['text', 'email', 'tel', ''];
const isText = field => field instanceof HTMLInputElement
    && TEXT.includes((field.getAttribute('type') || '').toLowerCase());
const inputsNear = field => [...(field.form ? field.form.elements : field.getRootNode()
    .querySelectorAll('input'))].filter(f => f instanceof HTMLInputElement);
const userFieldFor = password => {
    const all = inputsNear(password);
    return all.slice(0, all.indexOf(password)).reverse().find(f => isText(f) && shown(f));
};
const looksLikeUser = field => isText(field) && (field.type === 'email'
    || /user|email/.test(field.autocomplete)
    || /user|login|e-?mail/i.test(field.name + ' ' + field.id));
// Not the digits on the back of a card, nor codes that are good for one use only.
const CODE = new RegExp('cvc|cvv|security.?code|card.?code|one.?time|2fa|'
    + '(^|[^a-z])(csc|t?otp)|(csc|otp)($|[^a-z])', 'i');
const isCode = field => /cc-csc|one-time-code/.test(field.getAttribute('autocomplete'))
    || CODE.test(field.name) || CODE.test(field.id);
"""

# Reports that a login field is in use, or one for an address or a card, and a
# login once it is sent. Pages without a real form count as sent when the
# password field goes away.
WATCH = """
if (window === top) (() => {
""" + PURPOSE + _COMMON + """
// 'null' for uploads that a site keeps apart from itself. Their address looks like the site's.
const post = message => self.origin !== 'null' && webkit.messageHandlers.@MESSAGE@.postMessage(
    JSON.stringify({origin: self.origin, ...message}));
const known = new Set();
const secrets = () => [...document.querySelectorAll('input[type=password]')]
    .filter(f => !isCode(f));
let lastUser = '', waiting = null, timer = 0, sent = '';

const typed = () => {
    const fields = new Set([...secrets(), ...known]);
    const filled = [...fields].filter(f => f.isConnected && f.value);
    if (!filled.length)
        return null;
    const values = filled.map(f => f.value);
    const twice = values.find((v, i) => values.indexOf(v) !== i);
    const chosen = filled.find(f => f.value === twice)
        || filled.find(f => f.autocomplete === 'new-password') || filled[0];
    const user = userFieldFor(filled[0]);
    return {kind: 'sent', username: (user && user.value) || lastUser, password: chosen.value};
};
const send = login => {
    clearInterval(timer);
    waiting = null;
    const text = JSON.stringify(login);
    if (login && text !== sent) {
        sent = text;
        post(login);
    }
};
const wait = () => {
    waiting = typed();
    clearInterval(timer);
    if (!waiting)
        return;
    let left = 20;
    timer = setInterval(() => {
        if (![...secrets(), ...known].some(shown))
            send(waiting);
        else if (!--left)
            clearInterval(timer), waiting = null;
    }, 500);
};
addEventListener('focusin', event => {
    const field = event.composedPath()[0];
    const kind = field instanceof HTMLElement && kindOf(field);
    if (kind)
        post({kind});
    if (!(field instanceof HTMLInputElement))
        return;
    const secret = field.type === 'password' && !isCode(field);
    if (secret)
        known.add(field);
    if (secret || looksLikeUser(field) && !kind)
        post({kind: 'field'});
}, true);
addEventListener('input', event => {
    const field = event.composedPath()[0];
    if (looksLikeUser(field))
        lastUser = field.value;
}, true);
addEventListener('submit', () => send(typed()), true);
addEventListener('keydown', event => {
    if (event.isTrusted && event.key === 'Enter' && known.has(event.composedPath()[0]))
        wait();
}, true);
addEventListener('click', event => {
    if (event.isTrusted && event.composedPath().some(e => e instanceof HTMLElement
            && e.matches('button, input[type=submit], input[type=button], [role=button]')))
        wait();
}, true);
addEventListener('pagehide', () => waiting && send(waiting));
})();
""".replace("@MESSAGE@", MESSAGE)

# Checks the address again at the moment of filling, in case the page moved on.
_FILL = _COMMON + """
if (window !== top || self.origin !== origin)
    return 'moved';
const put = (field, value) => {
    field.focus();
    field.value = value;
    field.dispatchEvent(new Event('input', {bubbles: true}));
    field.dispatchEvent(new Event('change', {bubbles: true}));
};
const active = document.activeElement;
const all = [...document.querySelectorAll('input')].filter(f => shown(f) && !f.readOnly);
const passwords = all.filter(f => f.type === 'password' && !isCode(f));
if (fresh) {
    const wanted = passwords.filter(f => f.autocomplete !== 'current-password');
    wanted.forEach(f => put(f, password));
    const user = wanted.length && userFieldFor(wanted[0]);
    return wanted.length ? 'filled ' + (user ? user.value : '') : 'none';
}
const target = passwords.find(f => f === active) || passwords[0];
if (target) {
    const user = userFieldFor(target);
    if (user && username)
        put(user, username);
    put(target, password);
    return 'filled';
}
const user = all.find(f => f === active && isText(f)) || all.find(looksLikeUser);
if (!user)
    return 'none';
put(user, username);
return 'user';
"""


def read_message(value):
    """The checked contents of a message from WATCH, or None."""
    try:
        message = json.loads(value.to_string())
        if all(isinstance(text, str) for text in message.values()) and (
                message["kind"] in ("field", "address", "card") or message["kind"] == "sent"
                and message["password"] and len(message["password"]) <= 1000
                and len(message["username"]) <= 500):
            return message
    except (ValueError, KeyError, AttributeError):
        pass
    return None


def fill(view, key, password, done, fresh=False):
    """Fill in a login. `fresh` puts a new password in empty new-password fields.

    `done(outcome)`: "filled", "user" (only the user name), "none" or "moved".
    With `fresh`, "filled" is followed by a space and the user name typed so far.
    """
    def finished(_view, result):
        try:
            done(view.call_async_javascript_function_finish(result).to_string())
        except GLib.Error as error:
            print(f"pipit: could not fill in the login: {error.message}")
            done("none")

    arguments = GLib.Variant("a{sv}", {
        "origin": GLib.Variant("s", key.origin), "username": GLib.Variant("s", key.username),
        "password": GLib.Variant("s", password), "fresh": GLib.Variant("d", fresh)})
    view.call_async_javascript_function(_FILL, -1, arguments, WORLD, None, None, finished)
