"""Give an existing account the admin role, or take it away.

    uv run python -m scripts.make_admin someone@example.com
    uv run python -m scripts.make_admin someone@example.com --remove

There is no screen for this on purpose: the first admin has to be made by someone with
access to the server, and an admin can not raise anyone else's rights from the browser.
"""

import argparse
import asyncio

from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import create_engine, create_session_factory
from app.models import Role, User


async def main(email: str, remove: bool) -> int:
    settings = get_settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with factory() as db:
            user = (
                await db.execute(select(User).where(func.lower(User.email) == email.lower()))
            ).scalar_one_or_none()
            if user is None:
                print(f"No account with the email {email}.")  # noqa: T201
                return 1
            user.role = Role.LECTURER if remove else Role.ADMIN
            # New rights or fewer rights: end the sessions so the next request sees them.
            user.token_version += 1
            await db.commit()
            print(f"{user.email} is now {user.role.value}.")  # noqa: T201
            return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("--remove", action="store_true", help="make the account a lecturer again")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.email, args.remove)))
