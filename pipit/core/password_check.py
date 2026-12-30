"""Find passwords that are easy to guess, used twice, or known from a leak."""

import hashlib
import re

LEAK_SERVICE = "https://api.pwnedpasswords.com/range/"
_COMMON = set("""123456 123456789 12345678 12345 1234567 password password1 123123 1234567890
000000 abc123 qwerty qwerty123 iloveyou admin welcome monkey login princess dragon letmein
sunshine football master shadow superman 111111 666666 654321 michael india123 welcome1
password123 admin123 qwertyuiop 1q2w3e4r 1qaz2wsx zxcvbnm asdfghjkl passw0rd p@ssw0rd p@ssword
india@123 test123 hello123 secret krishna""".split())


def weakness(password, username=""):
    """Why this password is easy to guess, or an empty text."""
    low = password.lower()
    if low in _COMMON or low.rstrip("0123456789!@#") in _COMMON:
        return "One of the most used passwords"
    if len(password) < 8:
        return "Too short"
    if len(set(low)) < 4:
        return "Only a few different characters"
    name = username.partition("@")[0].lower()
    if len(name) > 3 and name in low:
        return "Contains the user name"
    kinds = sum(bool(re.search(kind, password)) for kind in ("[a-z]", "[A-Z]", r"\d", r"[\W_]"))
    if kinds == 1 and len(password) < 14:
        return "Only one kind of character"
    return ""


def reused(passwords):
    """Groups of keys with the same password, from {key: password}."""
    groups = {}
    for key, password in passwords.items():
        groups.setdefault(password, []).append(key)
    return [sorted(keys) for keys in groups.values() if len({k[0] for k in keys}) > 1]


def fingerprint(password):
    """(what is sent, what is compared here): the password cannot be told from the first."""
    digest = hashlib.sha1(password.encode()).hexdigest().upper()
    return digest[:5], digest[5:]


def leaks(rest, answer):
    """How often a password is in known leaks, from the service's answer."""
    for line in answer.splitlines():
        found, _, count = line.strip().partition(":")
        if found == rest and count.isdigit():
            return int(count)
    return 0
