"""Everything of a profile in one file, locked with a password by GnuPG."""

import gzip
import io
import json
import shutil
import subprocess
import tempfile
import zlib

VERSION = 1
PARTS = ("settings", "bookmarks", "history", "reading", "groups", "shortcuts", "scripts",
         "passwords")
MOST = 200_000_000  # Bytes, unpacked
_GPG = ("--batch", "--quiet", "--no-tty", "--pinentry-mode", "loopback", "--passphrase-fd", "0",
        "--no-symkey-cache", "--status-fd", "2")


class WrongPassword(Exception):
    pass


def _gpg(arguments, password, contents):
    """Run GnuPG with a home of its own, so that the user's keys are left alone.

    Password and contents both go through its input, never into a file or the command line.
    """
    program = shutil.which("gpg")
    if not program:
        raise OSError("This needs the package gnupg.")
    with tempfile.TemporaryDirectory(prefix="pipit") as home:
        try:
            return subprocess.run(
                [program, "--homedir", home, *_GPG, *arguments],
                input=password.encode() + b"\n" + contents, capture_output=True, check=False)
        finally:
            # It starts a helper for this home, which would stay.
            subprocess.run(["gpgconf", "--homedir", home, "--kill", "all"], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def lock(contents, password):
    """The bytes of a backup file for a dictionary with some of PARTS."""
    if not password or "\n" in password:
        raise ValueError("Choose a password for the file.")
    data = gzip.compress(json.dumps({"pipit": VERSION, **contents}).encode())
    result = _gpg(["--symmetric", "--cipher-algo", "AES256", "--s2k-digest-algo", "SHA512",
                   "--s2k-count", "65011712", "--compress-algo", "none"], password, data)
    if result.returncode or not result.stdout:
        raise OSError(result.stderr.decode("utf-8", "replace")[-200:] or "GnuPG failed")
    return result.stdout


def unlock(data, password):
    """The dictionary in a backup file. Raises WrongPassword, or ValueError for other files."""
    result = _gpg(["--decrypt"], password, data)
    # GnuPG also opens files that are not locked at all: anybody could have made those.
    if (result.returncode or not result.stdout
            or b"[GNUPG:] DECRYPTION_OKAY" not in result.stderr.splitlines()):
        text = result.stderr.decode("utf-8", "replace").lower()
        if "no valid openpgp data" in text or "decrypt_message failed: unknown" in text:
            raise ValueError("This is not a backup file of Pipit.")
        raise WrongPassword("The password is not right, or the file is damaged.")
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(result.stdout)) as stream:
            text = stream.read(MOST + 1)
        found = json.loads(text) if len(text) <= MOST else None
        if not isinstance(found, dict) or not isinstance(found.get("pipit"), int):
            raise ValueError
    except (OSError, EOFError, ValueError, RecursionError, zlib.error):
        raise ValueError("This is not a backup file of Pipit.") from None
    if found["pipit"] > VERSION:
        raise ValueError("This file is from a newer Pipit. Update Pipit first.")
    return {part: found[part] for part in PARTS if part in found}
