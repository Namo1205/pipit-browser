"""Addresses and payment cards for filling in forms.

They are kept in the same encrypted keyring as the passwords, under these names in place
of a site. The three digits on the back of a card are never kept.
"""

import json
import re

ADDRESS, CARD = "pipit:address", "pipit:card"
FIELDS = {
    ADDRESS: (("name", "Full name"), ("company", "Company"), ("street", "Street and number"),
              ("street2", "Flat, floor, area"), ("city", "City"), ("region", "State or region"),
              ("postcode", "Postcode or PIN code"), ("country", "Country"), ("phone", "Phone"),
              ("email", "Email")),
    CARD: (("holder", "Name on the card"), ("number", "Card number"),
           ("month", "Month it ends (01-12)"), ("year", "Year it ends (such as 2029)")),
}
_BRANDS = (("Visa", r"4"), ("Mastercard", r"5[1-5]|2(2[2-9]|[3-6]|7[01]|720)"),
           ("American Express", r"3[47]"), ("RuPay", r"60|65|81|82|508"), ("Discover", r"6011|64"),
           ("Diners Club", r"3[068]"), ("JCB", r"35"), ("Maestro", r"5018|5020|5038|6304"))


def valid_number(digits):
    """The check every card number passes, against typing mistakes."""
    if not re.fullmatch(r"\d{12,19}", digits):
        return False
    total = 0
    for place, digit in enumerate(reversed(digits)):
        value = int(digit) * (1 + place % 2)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def brand(digits):
    return next((name for name, start in _BRANDS if re.match(start, digits)), "Card")


def clean(kind, values):
    """(checked values, "") or (None, what is wrong)."""
    found = {key: " ".join(str(values.get(key, "")).split())[:200] for key, _ in FIELDS[kind]}
    if kind == ADDRESS:
        if not found["name"] and not found["street"]:
            return None, "Enter at least a name or a street."
        return found, ""
    found["number"] = re.sub(r"[\s-]", "", found["number"])
    if not valid_number(found["number"]):
        return None, "This card number has a typing mistake."
    month, year = found["month"], found["year"]
    if not month.isdigit() or not 1 <= int(month) <= 12:
        return None, "The month is a number from 1 to 12."
    if re.fullmatch(r"\d\d", year):
        year = "20" + year
    if not re.fullmatch(r"20\d\d", year):
        return None, "The year has four digits, such as 2029."
    found["month"], found["year"] = f"{int(month):02d}", year
    return found, ""


def title(kind, values):
    """The name in the list. It shows no more of a card than its last digits."""
    if kind == CARD:
        number = values["number"]
        return f"{brand(number)} ending {number[-4:]}, until {values['month']}/{values['year'][2:]}"
    return ", ".join(text for text in (
        values["name"], values["street"], values["city"], values["postcode"]) if text)[:120]


def pack(values):
    return json.dumps(values, ensure_ascii=False)


def unpack(kind, text):
    """The values that were stored, or None."""
    try:
        stored = json.loads(text)
        return {key: str(stored.get(key, "")) for key, _name in FIELDS[kind]}
    except (ValueError, AttributeError, TypeError):
        return None


def for_form(kind, values):
    """What goes into fields, by the names that web pages use for them (autocomplete)."""
    if kind == CARD:
        month, year = values["month"], values["year"]
        return {"cc-name": values["holder"], "cc-number": values["number"], "cc-exp-month": month,
                "cc-exp-year": year, "cc-exp": f"{month}/{year[2:]}"}
    first, _, last = values["name"].partition(" ")
    if " " in last:
        first, _, last = values["name"].rpartition(" ")
    lines = [text for text in (values["street"], values["street2"]) if text]
    return {
        "name": values["name"], "given-name": first, "family-name": last,
        "organization": values["company"], "street-address": "\n".join(lines),
        "address-line1": values["street"], "address-line2": values["street2"],
        "address-level2": values["city"], "address-level1": values["region"],
        "postal-code": values["postcode"], "country-name": values["country"],
        "country": values["country"], "tel": values["phone"],
        "tel-national": re.sub(r"^\+\d{1,3}[\s-]*", "", values["phone"]),
        "email": values["email"]}
