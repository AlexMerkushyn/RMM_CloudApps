"""
Create a Creator (superuser) account on a fresh install, or reset a Creator's password.
Usage: cd backend && set -a; . ./.env; set +a; venv/bin/python -m scripts.create_superuser <username> <email>
The password is asked interactively (never pass it on the command line or store it in files).
"""
import asyncio
import getpass
import sys

from sqlalchemy import func, select

from app.core.passwords import password_problem
from app.core.security import get_password_hash
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.models.user_group import UserGroup


async def main(username: str, email: str) -> None:
    username, email = username.strip().lower(), email.strip().lower()
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat: "):
        sys.exit("Passwords do not match")
    problem = password_problem(password, username)
    if problem:
        sys.exit(problem)

    async with AsyncSessionLocal() as db:
        group = (await db.execute(select(UserGroup).where(UserGroup.is_superuser.is_(True)))).scalars().first()
        if not group:
            sys.exit("No superuser group: run `alembic upgrade head` first")
        user = (await db.execute(select(User).where(func.lower(User.username) == username))).scalars().first()
        if user:
            user.hashed_password = get_password_hash(password)
            user.group_id = group.id
            user.is_active = True
            user.token_version = (user.token_version or 0) + 1
            print(f"Updated {username}: Creator, new password, other sessions ended")
        else:
            db.add(User(username=username, email=email, hashed_password=get_password_hash(password),
                        group_id=group.id, is_active=True))
            print(f"Created Creator {username}")
        await db.commit()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1], sys.argv[2]))
