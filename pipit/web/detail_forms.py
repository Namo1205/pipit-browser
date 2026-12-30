"""Fill in an address or a card when the user picks one.

As with logins, this only happens in the page itself and never in frames, and
the address of the page is checked again at the moment of filling.
"""

import json

from gi.repository import GLib

from .reader import WORLD

# What a field is for: by its autocomplete attribute, or else by its names. Also used by
# login_forms.WATCH to notice such fields.
PURPOSE = r"""
const TOKENS = ['name', 'given-name', 'family-name', 'organization', 'street-address',
    'address-line1', 'address-line2', 'address-level1', 'address-level2', 'postal-code',
    'country', 'country-name', 'tel', 'tel-national', 'email', 'cc-name', 'cc-number',
    'cc-exp', 'cc-exp-month', 'cc-exp-year'];
const WORDS = [
    ['cc-csc', /cvc|cvv|csc|security.?code/], ['cc-number', /card.?(num|no)|cc.?(num|no)\b|ccnum/],
    ['cc-name', /(name.?on|holder|owner).{0,6}card|card.?(holder|name)|cc.?name/],
    ['cc-exp-month', /exp\w*.?month|cc.?month/], ['cc-exp-year', /exp\w*.?year|cc.?year/],
    ['cc-exp', /expir|exp.?date|valid.?(till|thru|until)/],
    ['given-name', /first.?name|given.?name|fname/],
    ['family-name', /last.?name|surname|family.?name|lname/],
    ['organization', /company|organi[sz]ation/],
    ['postal-code', /postal|post.?code|zip|pin.?code/],
    ['address-line2', /address.?(line)?.?2|apartment|\bflat|landmark|floor/],
    ['address-line1', /address.?(line)?.?1|street|address/],
    ['address-level2', /city|town|district/], ['address-level1', /state|region|province/],
    ['country-name', /country/], ['tel', /phone|mobile|\btel/], ['email', /e-?mail/],
    ['name', /full.?name|your.?name|recipient|^name|\bname$/]];
const purposeOf = field => {
    if (!(field instanceof HTMLInputElement || field instanceof HTMLSelectElement
            || field instanceof HTMLTextAreaElement)
            || ['hidden', 'password', 'checkbox', 'radio', 'submit', 'button', 'search', 'file']
                .includes(field.type))
        return '';
    const said = (field.getAttribute('autocomplete') || '').toLowerCase().split(/\s+/).pop();
    if (TOKENS.includes(said))
        return said;
    if (said === 'username' || said === 'one-time-code' || said === 'cc-csc')
        return '';
    const labels = field.labels && field.labels[0] ? field.labels[0].innerText : '';
    const texts = [`${field.name} ${field.id}`, `${labels} ${field.placeholder || ''} `
        + (field.getAttribute('aria-label') || '')];
    for (const text of texts) {
        const found = WORDS.find(([, words]) => words.test(text.toLowerCase().trim()));
        if (found)
            return found[0] === 'cc-csc' ? '' : found[0];
    }
    return '';
};
// An email or a name alone belongs to other forms too, such as a sign-in.
const kindOf = field => {
    const purpose = purposeOf(field);
    if (purpose.startsWith('cc-'))
        return 'card';
    const own = field.form ? [...field.form.elements] : [...document.querySelectorAll(
        'input, select, textarea')];
    return purpose && own.some(e => /^(address|postal|street)/.test(purposeOf(e)))
        ? 'address' : '';
};
"""

_FILL = PURPOSE + r"""
if (window !== top || self.origin !== origin)
    return -1;
const wanted = JSON.parse(values);
const shown = field => !field.disabled && !field.readOnly && field.getClientRects().length > 0
    && getComputedStyle(field).visibility === 'visible';
const active = document.activeElement;
const fields = (active && active.form ? [...active.form.elements] : [...document.querySelectorAll(
    'input, select, textarea')]).filter(shown);
const tell = field => ['input', 'change', 'blur'].forEach(
    name => field.dispatchEvent(new Event(name, {bubbles: true})));
const put = (field, value) => {
    // Pages that watch the property itself, as React does, only see the original setter.
    const kind = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
    Object.getOwnPropertyDescriptor(kind.prototype, 'value').set.call(field, value);
};
const pick = (field, value) => {
    const same = text => text.trim().toLowerCase() === value.toLowerCase();
    const number = /^\d+$/.test(value) ? Number(value) : null;
    const options = [...field.options];
    const found = options.find(o => same(o.value) || same(o.text))
        || number !== null && options.find(o => [o.value, o.text].some(t => /^\d+$/.test(t.trim())
            && (Number(t) === number || Number(t) === number % 100)))
        || options.find(o => value.length > 3 && o.text.toLowerCase().includes(value.toLowerCase()));
    if (found)
        field.value = found.value;
    return Boolean(found);
};
let count = 0;
for (const field of fields) {
    let purpose = purposeOf(field), value = wanted[purpose];
    if (purpose === 'address-line1' && !fields.some(f => purposeOf(f) === 'address-line2'))
        value = (wanted['street-address'] || '').replace('\n', ', ');
    if (purpose === 'cc-exp' && value && (field.maxLength > 6 || /y{4}/i.test(field.placeholder)))
        value = value.replace('/', '/20');
    if (!value || (field.value && field !== active && !(field instanceof HTMLSelectElement)))
        continue;
    if (field instanceof HTMLSelectElement ? pick(field, value) : (put(field, value), true)) {
        tell(field);
        count++;
    }
}
return count;
"""


def fill(view, origin, values, done):
    """`values` by autocomplete name. `done(count)` of the fields, -1 if the page has moved."""
    def finished(_view, result):
        try:
            done(int(view.call_async_javascript_function_finish(result).to_double()))
        except GLib.Error as error:
            print(f"pipit: could not fill in the form: {error.message}")
            done(0)

    arguments = GLib.Variant("a{sv}", {"origin": GLib.Variant("s", origin),
                                       "values": GLib.Variant("s", json.dumps(values))})
    view.call_async_javascript_function(_FILL, -1, arguments, WORLD, None, None, finished)
