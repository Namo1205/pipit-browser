"""Small program that fetches one file of a Pipit release.

A program of its own, so that the browser does not keep Python's network
code in memory. Usage: update_tool.py ADDRESS FILE [SHA256]
"""

import hashlib
import os
import sys
import time

MAX_BYTES = 50_000_000
TRIES, TIMEOUT = 3, 10


def fetch(address):
    from urllib.request import Request, urlopen
    if not address.startswith("https://"):
        raise ValueError("not an https address")
    with urlopen(Request(address, headers={"User-Agent": "Pipit"}), timeout=TIMEOUT) as reply:
        if not reply.geturl().startswith("https://"):
            raise ValueError("redirected to an unsafe address")
        data = reply.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("the file is too large")
    return data


def main(address, target, checksum=""):
    for attempt in range(1, TRIES + 1):
        try:
            data = fetch(address)
            break
        except OSError as error:
            if attempt == TRIES or getattr(error, "code", 0) == 404:
                raise
            time.sleep(attempt)
    if checksum and hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError("the file is damaged")
    temporary = target + ".part"
    with open(temporary, "wb") as stream:
        stream.write(data)
    os.replace(temporary, target)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception as problem:  # Shown to the user by the browser.
        sys.exit(f"{problem}")
