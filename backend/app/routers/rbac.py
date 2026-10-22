"""
Groups ("categories" of users) and the permission catalog.
Rules (docs/RBAC_REWORK_PLAN.md §2.3): users.groups:write manages non-system groups that grant
nothing beyond the actor's own permissions, never the actor's own group. System groups (Creator,
"no access") are edited only by Creator; the Creator group's permissions are implicit (everything).
"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import InvalidPermissions, catalog_for_client, exceeding_keys, normalize_permissions
from app.db.session import get_db
from app.dependencies import (
    check_any_permission, check_permission, client_ip, effective_permissions, get_current_user, is_superuser,
)
from app.models.user import User
from app.models.user_group import UserGroup
from app.schemas.user_group import UserGroupCreate, UserGroupResponse, UserGroupUpdate
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/rbac", tags=["rbac"])


def _forbid(detail: str):
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _validated(permissions) -> dict:
    try:
        return normalize_permissions(permissions)
    except InvalidPermissions as e:
        raise HTTPException(status_code=422, detail=str(e))


def _ensure_within_actor(actor: User, permissions: dict):
    if is_superuser(actor):
        return
    over = exceeding_keys(permissions, effective_permissions(actor))
    if over:
        _forbid(f"לא ניתן להעניק הרשאות גבוהות משלך: {', '.join(over)}")


def _ensure_can_edit_group(actor: User, group: UserGroup):
    if is_superuser(actor):
        return
    if group.is_superuser or group.is_system:
        _forbid("רק Creator יכול לערוך קבוצות מערכת")
    from app.services.user_groups import groups_of
    if any(g.id == group.id for g in groups_of(actor)):
        _forbid("לא ניתן לערוך את הקבוצה שלך")
    _ensure_within_actor(actor, group.permissions or {})


async def _name_taken(db: AsyncSession, name: str, exclude_id: UUID | None = None) -> bool:
    q = select(UserGroup.id).where(func.lower(UserGroup.name) == name.strip().lower())
    if exclude_id:
        q = q.where(UserGroup.id != exclude_id)
    return (await db.execute(q)).first() is not None


async def _with_counts(db: AsyncSession, groups: list[UserGroup]) -> list[UserGroupResponse]:
    from app.models.user import user_group_members
    counts = dict((await db.execute(select(User.group_id, func.count(User.id)).group_by(User.group_id))).all())
    for gid, n in (await db.execute(select(user_group_members.c.group_id, func.count()).group_by(user_group_members.c.group_id))).all():
        counts[gid] = counts.get(gid, 0) + n      # members through an extra group count too
    out = []
    for g in groups:
        item = UserGroupResponse.model_validate(g)
        item.user_count = counts.get(g.id, 0)
        out.append(item)
    return out


async def _audit(request: Request, actor: User, action: str, group_id, details: dict):
    await log_audit_event(
        user_id=actor.id, user_name=actor.username, action=action, module="users.groups",
        target_id=str(group_id), status=200, ip_address=client_ip(request), details=details,
    )


@router.get("/catalog")
async def get_catalog(_user: User = Depends(get_current_user)):
    """Permission categories and keys (single source: app/core/permissions.py)."""
    return catalog_for_client()


@router.get("/groups", response_model=list[UserGroupResponse])
async def get_groups(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(check_any_permission(["users", "users.groups"], "read")),
):
    result = await db.execute(select(UserGroup).order_by(UserGroup.is_superuser.desc(), UserGroup.is_system.desc(), UserGroup.name))
    return await _with_counts(db, list(result.scalars().all()))


@router.post("/groups", response_model=UserGroupResponse, status_code=status.HTTP_201_CREATED)
async def create_group(
    group_data: UserGroupCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("users.groups", "write")),
):
    name = group_data.name.strip()
    if await _name_taken(db, name):
        raise HTTPException(status_code=400, detail="קבוצה בשם זה כבר קיימת")
    permissions = _validated(group_data.permissions)
    _ensure_within_actor(current_user, permissions)

    # is_system / is_superuser are never taken from the client
    new_group = UserGroup(name=name, is_system=False, is_superuser=False, permissions=permissions)
    db.add(new_group)
    await db.commit()
    await db.refresh(new_group)
    await _audit(request, current_user, "GROUP_CREATE", new_group.id, {"after": {"name": name, "permissions": permissions}})
    return (await _with_counts(db, [new_group]))[0]


@router.put("/groups/{group_id}", response_model=UserGroupResponse)
async def update_group(
    group_id: UUID,
    group_data: UserGroupUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("users.groups", "write")),
):
    group = await db.get(UserGroup, group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    _ensure_can_edit_group(current_user, group)
    before = {"name": group.name, "permissions": group.permissions}

    if group_data.name is not None and group_data.name.strip() != group.name:
        if group.is_system:
            raise HTTPException(status_code=400, detail="לא ניתן לשנות שם של קבוצת מערכת")
        if await _name_taken(db, group_data.name, group.id):
            raise HTTPException(status_code=400, detail="קבוצה בשם זה כבר קיימת")
        group.name = group_data.name.strip()
    if group_data.permissions is not None:
        if group.is_superuser:
            raise HTTPException(status_code=400, detail="לקבוצת Creator יש תמיד את כל ההרשאות")
        permissions = _validated(group_data.permissions)
        _ensure_within_actor(current_user, permissions)
        group.permissions = permissions

    await db.commit()
    await db.refresh(group)
    await _audit(request, current_user, "GROUP_UPDATE", group.id,
                 {"before": before, "after": {"name": group.name, "permissions": group.permissions}})
    return (await _with_counts(db, [group]))[0]


@router.delete("/groups/{group_id}")
async def delete_group(
    group_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(check_permission("users.groups", "write")),
):
    group = await db.get(UserGroup, group_id)
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    if group.is_system or group.is_superuser:
        raise HTTPException(status_code=400, detail="לא ניתן למחוק קבוצת מערכת")
    _ensure_can_edit_group(current_user, group)
    from app.services.user_groups import in_group
    if (await db.execute(select(User.id).where(in_group(group_id)).limit(1))).first():
        raise HTTPException(status_code=400, detail="לא ניתן למחוק קבוצה שיש בה משתמשים")

    before = {"name": group.name, "permissions": group.permissions}
    await db.delete(group)
    await db.commit()
    await _audit(request, current_user, "GROUP_DELETE", group_id, {"before": before})
    return {"message": "Group deleted successfully"}
