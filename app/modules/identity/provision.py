"""Create an account through a local operator command; no password command-line argument."""

import argparse
import asyncio
import getpass
import sys

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.config import load_settings
from app.database import Database, event_loop_factory
from app.modules.identity.schemas import AccountInput
from app.modules.identity.service import provision_account


async def create(account: AccountInput, role: str) -> None:
    database = Database(load_settings())
    try:
        await database.probe()
        async with database.sessions() as session:
            user = await provision_account(session, account, role)
            print(f"Account created: {user.username}; role={user.role}; id={user.id}")
    finally:
        await database.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    parser.add_argument("--role", choices=["member", "admin"], default="member")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error(
            "Use an interactive terminal; passwords must not be piped or passed as arguments"
        )
    password = getpass.getpass("Password (12-128 characters): ")
    repeated = getpass.getpass("Repeat password: ")
    if password != repeated:
        print("Passwords do not match.", file=sys.stderr)
        return 1
    try:
        account = AccountInput(username=args.username, password=password)
        with asyncio.Runner(loop_factory=event_loop_factory) as runner:
            runner.run(create(account, args.role))
    except (ValidationError, SQLAlchemyError, RuntimeError, ValueError) as exc:
        # Do not print exception values: these may include credential-bearing inputs or parameters.
        print(
            f"Account creation failed ({type(exc).__name__}); check inputs and migration.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
