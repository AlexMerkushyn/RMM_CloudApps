"""The bell next to the profile (services/notifications.py): GET /notifications — what needs a look, filtered by the
user's own permissions inside (an item a user may not open is never returned)."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import get_current_user
from app.models.user import User

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
async def list_notifications(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.services import notifications
    return {"items": await notifications.for_user(db, user)}
