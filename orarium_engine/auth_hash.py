"""Generate the coordinator password hash and session secret for deployment.

Run locally, never on the server:

    python -m orarium_engine.auth_hash
    python -m orarium_engine.auth_hash --password 'my long password'

The password is read without echo. Copy the two printed values into the Vercel
environment variables ``ORARIUM_COORDINATOR_PASSWORD_HASH`` and
``ORARIUM_SESSION_SECRET``. The plain password is never stored.
"""

from __future__ import annotations

import argparse
import getpass
import secrets

from .auth import hash_password


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--password", help="read the password from the argument instead of a prompt")
    args = parser.parse_args()
    password = args.password or getpass.getpass("Coordinator password: ")
    if len(password) < 8:
        parser.error("The password must be at least 8 characters.")
    print("ORARIUM_COORDINATOR_PASSWORD_HASH=" + hash_password(password))
    print("ORARIUM_SESSION_SECRET=" + secrets.token_hex(32))


if __name__ == "__main__":
    main()