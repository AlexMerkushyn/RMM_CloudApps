"""
Users. Rules (docs/RBAC_REWORK_PLAN.md §2.3–2.5):
- users:write manages accounts whose group does not exceed the actor's own permissions,
  never itself and never passwords of existing accounts;
- only the superuser (Creator) resets other users' passwords and assigns the Creator group;
- everyone changes their own password (old password required) and their own profile;
- the last active Creator cannot be removed, and nobody deletes or deactivates themselves;
- a user may be in several groups (owner 2026-10-22): `group_ids` — the first is the main one (users.group_id), the
  others are extra (user_group_members); every one of them must be within the actor's permissions, and the
  permissions of all apply (dependencies.effective_permissions);
- profile fields (phone, city, address, gender, avatar, photo) — the user's own, or by a manager of the user.
"""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import security, sessions
from app.core.passwords import password_problem
from app.core.permissions import exceeding_keys
from app.db.session import get_db
from app.dependencies import (
    check_permission, client_ip, effective_permissions, get_current_user, is_superuser, require_superuser,
)
from app.models.user import User
from app.models.user_group import UserGroup
from app.schemas.user_group import UserGroupResponse
from app.services import user_mail
from app.utils.audit_logger import log_audit_event

router = APIRouter(prefix="/users", tags=["users"])

USERNAME_PATTERN = r"^[a-z0-9][a-z0-9._-]{1,63}$"
AVATAR_PATTERN = r"^(|photo|icon:[a-z0-9_]{2,30})$"          # «icon:<key>» = components/Users/avatars.tsx
GENDERS = ("", "male", "female", "other")


class ProfileFields(BaseModel):
    """The profile part every form shares (owner 2026-10-22)."""
    phone: str | None = Field(None, max_length=40)
    city: str | None = Field(None, max_length=120)
    address: str | None = Field(None, max_length=255)
    gender: str | None = None
    avatar: str | None = Field(None, pattern=AVATAR_PATTERN)

    @field_validator("gender")
    @classmethod
    def _gender(cls, v):
        if v is not None and v not in GENDERS:
            raise ValueError("מגדר: male / female / other")
        return v


class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str
    full_name: str | None = None
    group_id: UUID | None = None
    group_ids: list[UUID] | None = None   # several groups: the first is the main one (owner 2026-10-22)
    send_email: bool = True          # e-mail the login details (services/user_mail.py, template user_welcome)
    mfa_enabled: bool = False        # two-factor (Duo) on from the start: Duo enrolls the phone at the first login

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        import re
        v = v.strip().lower()
        if not re.match(USERNAME_PATTERN, v):
            raise ValueError("שם משתמש: 2–64 תווים, אותיות לטיניות קטנות, ספרות, נקודה, מקף או קו תחתון")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return v.strip().lower()


class UserUpdate(ProfileFields):
    """No password field: passwords change only via /change-password (own) or /{id}/reset-password (Creator)."""
    full_name: str | None = None
    email: EmailStr | None = None
    group_id: UUID | None = None
    group_ids: list[UUID] | None = None
    is_active: bool | None = None
    force_password_change: bool | None = None

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        return v.strip().lower() if v else v


class ProfileUpdate(ProfileFields):
    full_name: str | None = None
    email: EmailStr | None = None

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        return v.strip().lower() if v else v


class GroupRef(BaseModel):
    id: UUID
    name: str
    is_superuser: bool = False

    class Config:
        from_attributes = True


class UserOut(BaseModel):
    id: UUID
    username: str
    email: EmailStr
    full_name: str | None = None
    group_id: UUID | None = None
    group: UserGroupResponse | None = None
    extra_groups: list[GroupRef] = []
    is_active: bool
    force_password_change: bool
    mfa_enabled: bool = False
    phone: str | None = None
    city: str | None = None
    address: str | None = None
    gender: str | None = None
    avatar: str | None = None
    photo: str | None = None
    pbx_extension: str | None = None      # the internal number on the company PBX (docs/asterisc/), set under «טלפוניה»

    class Config:
        from_attributes = True


class PasswordChangeRequest(BaseModel):
    old_password: str
    new_password: str


class PasswordResetRequest(BaseModel):
    new_password: str
    send_email: bool = True          # e-mail the temporary password (template password_reset)


class UserCreatedOut(UserOut):
    email_sent: bool | None = None   # None = not requested
    email_error: str | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _forbid(detail: str):
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _check_password(password: str, username: str):
    problem = password_problem(password, username)
    if problem:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=problem)


async def _load_user(db: AsyncSession, user_id: UUID) -> User:
    res = await db.execute(select(User).options(selectinload(User.group)).where(User.id == user_id))
    user = res.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


async def _load_group(db: AsyncSession, group_id: UUID) -> UserGroup:
    group = await db.get(UserGroup, group_id)
    if not group:
        raise HTTPException(status_code=400, detail="Group not found")
    return group


def _group_within_actor(actor: User, group: UserGroup) -> bool:
    """A non-superuser may only handle groups that grant nothing beyond the actor's own permissions."""
    if is_superuser(actor):
        return True
    if group.is_superuser:
        return False
    return not exceeding_keys(group.permissions or {}, effective_permissions(actor))


def _ensure_can_manage(actor: User, target: User):
    from app.services.user_groups import groups_of
    if is_superuser(actor):
        return
    if target.id == actor.id:
        _forbid("לא ניתן לערוך את המשתמש שלך דרך ניהול משתמשים")
    if not target.group or not all(_group_within_actor(actor, g) for g in groups_of(target)):
        _forbid("אין הרשאה לנהל משתמש עם הרשאות גבוהות משלך")


async def _active_superusers(db: AsyncSession) -> int:
    from app.services.user_groups import in_superuser_group
    res = await db.execute(select(func.count(User.id)).where(in_superuser_group(), User.is_active.is_(True)))
    return res.scalar() or 0


async def _resolve_groups(db: AsyncSession, actor: User, group_id: UUID | None, group_ids: list[UUID] | None) -> list[UserGroup]:
    """The groups asked for: `group_ids` (first = main) or the single `group_id`; each one within the actor."""
    ids = list(dict.fromkeys(group_ids or ([group_id] if group_id else [])))
    if not ids:
        raise HTTPException(status_code=422, detail="חובה לבחור קבוצה")
    if len(ids) > 20:
        raise HTTPException(status_code=422, detail="עד 20 קבוצות למשתמש")
    groups = [await _load_group(db, gid) for gid in ids]
    for g in groups:
        if not _group_within_actor(actor, g):
            _forbid("אין הרשאה לשייך לקבוצה עם הרשאות גבוהות משלך")
    return groups


def _profile(user: User, data: dict) -> None:
    for k in ("phone", "city", "address", "gender", "avatar"):
        if k in data:
            v = (data[k] or "").strip() if isinstance(data[k], str) else data[k]
            setattr(user, k, v or None)       # an icon chosen: the photo stays stored (back to it with avatar=photo)


def _snapshot(user: User) -> dict:
    from app.services.user_groups import groups_of
    return {
        "username": user.username, "email": user.email, "full_name": user.full_name,
        "group": user.group.name if user.group else None, "groups": [g.name for g in groups_of(user)], "is_active": user.is_active,
        "force_password_change": user.force_password_change,
        "phone": user.phone, "city": user.city, "address": user.address, "gender": user.gender, "avatar": user.avatar,
    }


async def _audit(request: Request, actor: User, action: str, target: User | None, details: dict | None = None):
    await log_audit_event(
        user_id=actor.id, user_name=actor.username, action=action, module="users",
        target_id=str(target.id) if target else None, status=200,
        ip_address=client_ip(request), details=details,
    )


async def _reload(db: AsyncSession, user_id: UUID) -> User:
    """Re-read a user with its (possibly changed) group, without expiring other objects such as the actor."""
    res = await db.execute(
        select(User).options(selectinload(User.group)).where(User.id == user_id).execution_options(populate_existing=True)
    )
    return res.scalars().one()


# ---------------------------------------------------------------------------
# Self-service
# ---------------------------------------------------------------------------

@router.post("/change-password")
async def change_password(
    body: PasswordChangeRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Change your own password. Ends all other sessions and returns a fresh token for this one."""
    if not security.verify_password(body.old_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="הסיסמה הנוכחית שגויה")
    if body.new_password == body.old_password:
        raise HTTPException(status_code=422, detail="הסיסמה החדשה חייבת להיות שונה מהנוכחית")
    _check_password(body.new_password, current_user.username)

    current_user.hashed_password = security.get_password_hash(body.new_password)
    current_user.force_password_change = False
    current_user.token_version = (current_user.token_version or 0) + 1
    await db.commit()
    await _audit(request, current_user, "PASSWORD_CHANGE", current_user)
    from app.routers.auth import deliver_token
    return {"message": "Password changed successfully", **deliver_token(response, request, security.create_user_token(current_user))}


@router.put("/me", response_model=UserOut)
async def update_profile(
    body: ProfileUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    before = _snapshot(current_user)
    data = body.model_dump(exclude_unset=True)
    if data.get("email") and data["email"] != current_user.email:
        taken = await db.execute(select(User.id).where(func.lower(User.email) == data["email"], User.id != current_user.id))
        if taken.first():
            raise HTTPException(status_code=400, detail="כתובת האימייל כבר בשימוש")
        current_user.email = data["email"]
    if "full_name" in data:
        current_user.full_name = data["full_name"]
    _profile(current_user, data)
    await db.commit()
    user = await _reload(db, current_user.id)
    await _audit(request, current_user, "PROFILE_UPDATE", user, {"before": before, "after": _snapshot(user)})
    return user


async def _set_photo(db: AsyncSession, user: User, file: UploadFile) -> None:
    from app.services.user_photo import PhotoError, to_data_uri
    try:
        user.photo = to_data_uri(await file.read(8 * 1024 * 1024 + 1))
    except PhotoError as e:
        raise HTTPException(status_code=422, detail=str(e))
    user.avatar = "photo"


@router.post("/me/photo", response_model=UserOut)
async def upload_my_photo(request: Request, file: UploadFile = File(...), current_user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    """The own profile photo (an image; stored as a small JPEG)."""
    await _set_photo(db, current_user, file)
    await db.commit()
    await _audit(request, current_user, "PROFILE_PHOTO", current_user)
    return await _reload(db, current_user.id)


@router.delete("/me/photo", response_model=UserOut)
async def delete_my_photo(request: Request, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    current_user.photo = None
    if current_user.avatar == "photo":
        current_user.avatar = None
    await db.commit()
    await _audit(request, current_user, "PROFILE_PHOTO_DELETE", current_user)
    return await _reload(db, current_user.id)


# ---------------------------------------------------------------------------
# «חתימה למיילים» (owner 2026-11-28, services/mail_signature.py): only the own signature; added to the e-mails the user sends
# ---------------------------------------------------------------------------

class SignatureIn(BaseModel):
    text: str | None = Field(default=None, max_length=4000)
    image_place: str | None = Field(default=None, max_length=8)


@router.get("/me/signature")
async def my_signature(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.services import mail_signature
    return mail_signature.out(await mail_signature.get(db, current_user.id))


@router.put("/me/signature")
async def save_my_signature(body: SignatureIn, request: Request, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.services import mail_signature
    try:
        row = await mail_signature.save(db, current_user.id, body.text, body.image_place)
    except mail_signature.SignatureError as e:
        raise HTTPException(status_code=422, detail=str(e))
    await db.commit()
    await _audit(request, current_user, "PROFILE_SIGNATURE_UPDATE", current_user)
    return mail_signature.out(row)


@router.post("/me/signature/image")
async def upload_signature_image(request: Request, file: UploadFile = File(...), current_user: User = Depends(get_current_user),
                                 db: AsyncSession = Depends(get_db)):
    from app.services import mail_signature
    try:
        row = await mail_signature.set_image(db, current_user.id, await file.read(mail_signature.UPLOAD_MAX + 1))
    except mail_signature.SignatureError as e:
        raise HTTPException(status_code=422, detail=str(e))
    await db.commit()
    await _audit(request, current_user, "PROFILE_SIGNATURE_IMAGE", current_user)
    return mail_signature.out(row)


@router.delete("/me/signature/image")
async def delete_signature_image(request: Request, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.services import mail_signature
    row = await mail_signature.remove_image(db, current_user.id)
    await db.commit()
    await _audit(request, current_user, "PROFILE_SIGNATURE_IMAGE_DELETE", current_user)
    return mail_signature.out(row)


# ---------------------------------------------------------------------------
# Administration
# ---------------------------------------------------------------------------

@router.get("/", response_model=list[UserOut])
async def read_users(
    skip: int = 0,
    limit: int = 500,
    current_user: User = Depends(check_permission("users", "read")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(User).options(selectinload(User.group)).order_by(User.username).offset(skip).limit(limit)
    )
    return result.scalars().all()


@router.post("/", response_model=UserCreatedOut)
async def create_user(
    user: UserCreate,
    request: Request,
    current_user: User = Depends(check_permission("users", "write")),
    db: AsyncSession = Depends(get_db),
):
    groups = await _resolve_groups(db, current_user, user.group_id, user.group_ids)
    group = groups[0]

    res = await db.execute(select(User).where(
        (func.lower(User.username) == user.username) | (func.lower(User.email) == user.email)
    ))
    if res.scalars().first():
        raise HTTPException(status_code=400, detail="שם המשתמש או האימייל כבר רשומים")
    _check_password(user.password, user.username)
    if user.mfa_enabled:
        from app.services import mfa_service
        if not (await mfa_service.load_duo(db)).active:
            raise HTTPException(status_code=400, detail="Duo לא מוגדר במערכת — אי אפשר להפעיל אימות דו-שלבי (אבטחה וגישה ← כניסה ואימות דו-שלבי)")

    # The initial password is temporary: the user must replace it at first login
    db_user = User(
        username=user.username,
        email=user.email,
        hashed_password=security.get_password_hash(user.password),
        full_name=user.full_name,
        group_id=group.id,
        force_password_change=True,
        mfa_enabled=user.mfa_enabled,
        mfa_enabled_at=datetime.utcnow() if user.mfa_enabled else None,
    )
    db_user.extra_groups = groups[1:]
    db.add(db_user)
    await db.commit()
    created = await _reload(db, db_user.id)
    sent, error = None, None
    if user.send_email:
        sent, error = await user_mail.send_login_details(db, "user_welcome", created, user.password, request, current_user)
    await _audit(request, current_user, "USER_CREATE", created, {"after": _snapshot(created), "email_sent": sent, "email_error": error,
                                                                 "mfa_enabled": user.mfa_enabled})
    out = UserCreatedOut.model_validate(created)
    out.email_sent, out.email_error = sent, error
    return out


@router.put("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: UUID,
    user_in: UserUpdate,
    request: Request,
    current_user: User = Depends(check_permission("users", "write")),
    db: AsyncSession = Depends(get_db),
):
    user = await _load_user(db, user_id)
    _ensure_can_manage(current_user, user)
    before = _snapshot(user)
    data = user_in.model_dump(exclude_unset=True)
    was_superuser = is_superuser(user)
    revoke = False

    if data.get("group_ids") is not None or (data.get("group_id") and data["group_id"] != user.group_id):
        from app.services.user_groups import groups_of
        keep = data.get("group_ids") if data.get("group_ids") is not None else [data["group_id"]] + [g.id for g in user.extra_groups]
        groups = await _resolve_groups(db, current_user, None, keep)
        for g in groups_of(user):                 # a group taken away must be within the actor too
            if g.id not in {x.id for x in groups} and not _group_within_actor(current_user, g):
                _forbid("אין הרשאה להסיר קבוצה עם הרשאות גבוהות משלך")
        if was_superuser and not any(g.is_superuser for g in groups) and user.is_active and await _active_superusers(db) <= 1:
            _forbid("לא ניתן להסיר את ה-Creator הפעיל האחרון")
        user.group_id = groups[0].id
        user.extra_groups = groups[1:]            # permissions are read per request — no new token needed
    elif "group_id" in data and data["group_id"] is None:
        raise HTTPException(status_code=422, detail="חובה לבחור קבוצה")

    if data.get("is_active") is False and user.is_active:
        if user.id == current_user.id:
            _forbid("לא ניתן להשבית את המשתמש שלך")
        if was_superuser and await _active_superusers(db) <= 1:
            _forbid("לא ניתן להשבית את ה-Creator הפעיל האחרון")
        user.is_active = False
        revoke = True
    elif data.get("is_active") is True:
        user.is_active = True

    if data.get("email") and data["email"] != user.email:
        taken = await db.execute(select(User.id).where(func.lower(User.email) == data["email"], User.id != user.id))
        if taken.first():
            raise HTTPException(status_code=400, detail="כתובת האימייל כבר בשימוש")
        user.email = data["email"]
    if "full_name" in data:
        user.full_name = data["full_name"]
    _profile(user, data)
    if data.get("force_password_change") is not None:
        user.force_password_change = data["force_password_change"]
    if revoke:
        user.token_version = (user.token_version or 0) + 1

    await db.commit()
    updated = await _reload(db, user.id)
    await _audit(request, current_user, "USER_UPDATE", updated, {"before": before, "after": _snapshot(updated)})
    return updated


@router.post("/{user_id}/photo", response_model=UserOut)
async def upload_user_photo(user_id: UUID, request: Request, file: UploadFile = File(...),
                            current_user: User = Depends(check_permission("users", "write")), db: AsyncSession = Depends(get_db)):
    user = await _load_user(db, user_id)
    _ensure_can_manage(current_user, user)
    await _set_photo(db, user, file)
    await db.commit()
    await _audit(request, current_user, "USER_PHOTO", user)
    return await _reload(db, user.id)


@router.delete("/{user_id}/photo", response_model=UserOut)
async def delete_user_photo(user_id: UUID, request: Request, current_user: User = Depends(check_permission("users", "write")),
                            db: AsyncSession = Depends(get_db)):
    user = await _load_user(db, user_id)
    _ensure_can_manage(current_user, user)
    user.photo = None
    if user.avatar == "photo":
        user.avatar = None
    await db.commit()
    await _audit(request, current_user, "USER_PHOTO_DELETE", user)
    return await _reload(db, user.id)


@router.post("/{user_id}/reset-password")
async def reset_password(
    user_id: UUID,
    body: PasswordResetRequest,
    request: Request,
    current_user: User = Depends(require_superuser),
    db: AsyncSession = Depends(get_db),
):
    """Creator only: set a temporary password; the user must change it at next login, all sessions end."""
    user = await _load_user(db, user_id)
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="את הסיסמה שלך יש לשנות דרך 'שינוי סיסמה'")
    _check_password(body.new_password, user.username)
    user.hashed_password = security.get_password_hash(body.new_password)
    user.force_password_change = True
    user.token_version = (user.token_version or 0) + 1
    await db.commit()
    await sessions.clear_failed_logins(user.username)
    sent, error = None, None
    if body.send_email:
        sent, error = await user_mail.send_login_details(db, "password_reset", user, body.new_password, request, current_user)
    await _audit(request, current_user, "PASSWORD_RESET", user, {"email_sent": sent, "email_error": error})
    return {"ok": True, "email_sent": sent, "email_error": error}


@router.post("/{user_id}/logout-all")
async def logout_user_everywhere(
    user_id: UUID,
    request: Request,
    current_user: User = Depends(check_permission("users", "write")),
    db: AsyncSession = Depends(get_db),
):
    """End all sessions of a user (own sessions: /auth/logout-all)."""
    user = await _load_user(db, user_id)
    _ensure_can_manage(current_user, user)
    user.token_version = (user.token_version or 0) + 1
    await db.commit()
    await _audit(request, current_user, "USER_LOGOUT_ALL", user)
    return {"ok": True}


@router.delete("/{user_id}")
async def delete_user(
    user_id: UUID,
    request: Request,
    current_user: User = Depends(check_permission("users", "write")),
    db: AsyncSession = Depends(get_db),
):
    user = await _load_user(db, user_id)
    if user.id == current_user.id:
        _forbid("לא ניתן למחוק את המשתמש שלך")
    _ensure_can_manage(current_user, user)
    if is_superuser(user) and user.is_active and await _active_superusers(db) <= 1:
        _forbid("לא ניתן למחוק את ה-Creator הפעיל האחרון")
    before = _snapshot(user)
    # «מאגר מידע פנימי»: the personal articles go with the user (FK cascade) — their files are removed here
    from app.models.kms_article import KmsArticle
    from app.routers.internal_kms import remove_attachment_files
    await remove_attachment_files(db, (await db.execute(select(KmsArticle.id).where(KmsArticle.owner_id == user.id))).scalars().all())
    await db.delete(user)
    await db.commit()
    await log_audit_event(
        user_id=current_user.id, user_name=current_user.username, action="USER_DELETE", module="users",
        target_id=str(user_id), status=200, ip_address=client_ip(request), details={"before": before},
    )
    return {"ok": True}
