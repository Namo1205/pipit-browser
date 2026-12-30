"""Names of languages, to say which one a page is in."""

import re

_NAMES = dict(entry.split("=") for entry in (
    "af=Afrikaans am=Amharic ar=Arabic as=Assamese az=Azerbaijani be=Belarusian bg=Bulgarian "
    "bn=Bengali bs=Bosnian ca=Catalan cs=Czech cy=Welsh da=Danish de=German el=Greek en=English "
    "es=Spanish et=Estonian eu=Basque fa=Persian fi=Finnish fil=Filipino fr=French ga=Irish "
    "gl=Galician gu=Gujarati he=Hebrew hi=Hindi hr=Croatian hu=Hungarian hy=Armenian "
    "id=Indonesian is=Icelandic it=Italian ja=Japanese ka=Georgian kk=Kazakh km=Khmer kn=Kannada "
    "ko=Korean ky=Kyrgyz lo=Lao lt=Lithuanian lv=Latvian mk=Macedonian ml=Malayalam mn=Mongolian "
    "mr=Marathi ms=Malay my=Burmese nb=Norwegian ne=Nepali nl=Dutch nn=Norwegian no=Norwegian "
    "or=Odia pa=Punjabi pl=Polish ps=Pashto pt=Portuguese ro=Romanian ru=Russian si=Sinhala "
    "sk=Slovak sl=Slovenian sq=Albanian sr=Serbian sv=Swedish sw=Swahili ta=Tamil te=Telugu "
    "th=Thai tl=Filipino tr=Turkish uk=Ukrainian ur=Urdu uz=Uzbek vi=Vietnamese zh=Chinese "
    "zu=Zulu").split())


def main_part(code):
    """The language in a code such as pt-BR or en_IN.UTF-8."""
    return re.split(r"[-_.@]", code.strip().lower())[0]


def foreign(code, known):
    """The name of a page's language if it is none of those in `known`, or nothing."""
    code = main_part(code)
    return "" if code in {main_part(own) for own in known} else _NAMES.get(code, "")
