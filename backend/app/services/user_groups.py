"""
The security groups of a user (owner 2026-10-22): the main one (users.group_id) and the extra ones (user_group_members).
The permissions of all of them apply — app/dependencies.effective_permissions takes the highest level of each key, and a
user is Creator when any of the groups is the superuser group. Every query «who is Creator» goes through in_superuser_group.
"""
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, user_group_members
from app.models.user_group import UserGroup


def groups_of(user) -> list:
    """The main group first, then the extra ones (no duplicates)."""
    out, seen = [], set()
    for g in [getattr(user, "group", None), *(getattr(user, "extra_groups", None) or [])]:
        if g is not None and g.id not in seen:
            seen.add(g.id)
            out.append(g)
    return out


def in_superuser_group():
    """A WHERE condition on User: in the Creator group as the main or an extra group."""
    su = select(UserGroup.id).where(UserGroup.is_superuser.is_(True))
    return or_(User.group_id.in_(su), User.id.in_(select(user_group_members.c.user_id).where(user_group_members.c.group_id.in_(su))))


def in_group(group_id):
    """A WHERE condition on User: in this group as the main or an extra group."""
    return or_(User.group_id == group_id, User.id.in_(select(user_group_members.c.user_id).where(user_group_members.c.group_id == group_id)))


async def creator_emails(db: AsyncSession) -> list[str]:
    rows = (await db.execute(select(User.email).where(in_superuser_group(), User.is_active.is_(True), User.email.isnot(None)))).scalars().all()
    return sorted({e.strip().lower() for e in rows if e and "@" in e})
