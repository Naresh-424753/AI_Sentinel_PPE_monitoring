"""Admin > Privacy: face blur, data retention, and the AI quality numbers."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend import privacy
from backend.db import log_audit
from backend.security import require_role

router = APIRouter(tags=["privacy"])


class PrivacyBody(BaseModel):
    blur_faces: bool = False
    retention_days: int = 0


class PurgeBody(BaseModel):
    dry_run: bool = True


@router.get("/api/settings/privacy")
def get_privacy(user=Depends(require_role("ADMIN"))):
    return privacy.get_settings()


@router.put("/api/settings/privacy")
def put_privacy(body: PrivacyBody, user=Depends(require_role("ADMIN"))):
    try:
        s = privacy.save_settings(body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_audit(user["email"], "SETTINGS_PRIVACY_UPDATE", "settings", "privacy",
              f"blur_faces={s['blur_faces']}, retention_days={s['retention_days']}")
    return s


@router.post("/api/privacy/purge")
def purge(body: PurgeBody, user=Depends(require_role("ADMIN"))):
    """dry_run=true only counts what would be deleted."""
    if privacy.get_settings().get("retention_days", 0) <= 0:
        raise HTTPException(status_code=400, detail="Set 'Delete media older than' to at least 1 day and save first.")
    return privacy.run_purge(user["email"], dry_run=body.dry_run)