from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services import exclusions

router = APIRouter(prefix="/api/exclusions", tags=["exclusions"])


class ExclusionBody(BaseModel):
    account_id: str
    reason: str


@router.get("")
def list_exclusions() -> list[dict[str, str]]:
    return exclusions.read_account_exclusions()


@router.put("")
def upsert_exclusion(body: ExclusionBody) -> dict[str, str]:
    try:
        return exclusions.set_account_exclusion(body.account_id, body.reason)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{account_id}")
def delete_exclusion(account_id: str) -> dict[str, Any]:
    try:
        deleted = exclusions.remove_account_exclusion(account_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Exclusion not found.")
    return {"deleted": True, "accountId": account_id}
