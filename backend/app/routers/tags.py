from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services import tags

router = APIRouter(prefix="/api/tags", tags=["tags"])


class AssetTagBody(BaseModel):
    symbol: str
    asset_class: str
    region: str | None = None
    theme: str | None = None
    notes: str | None = None


@router.get("")
def list_tags() -> list[dict[str, Any]]:
    return tags.list_asset_tags()


@router.put("")
def upsert_tag(body: AssetTagBody) -> dict[str, Any]:
    try:
        return tags.upsert_asset_tag(
            symbol=body.symbol,
            asset_class=body.asset_class,
            region=body.region,
            theme=body.theme,
            notes=body.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{symbol}")
def delete_tag(symbol: str) -> dict[str, Any]:
    try:
        deleted = tags.delete_asset_tag(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Asset tag not found.")
    return {"deleted": True, "symbol": symbol.strip().upper()}
