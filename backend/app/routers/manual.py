from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import read_db
from app.services import manual

router = APIRouter(prefix="/api/manual", tags=["manual"])


class ManualAccountBody(BaseModel):
    name: str
    institution: str


class ManualHoldingBody(BaseModel):
    account_id: str
    symbol: str
    description: str = ""
    quantity: float = 1.0
    cash_equivalent: bool = False
    quote_symbol: str = ""
    manual_value: float | None = None
    manual_as_of: str | None = None
    cost_basis: float | None = None
    acquired_date: str | None = None


@router.get("")
def get_manual_snapshot() -> dict[str, Any]:
    with read_db() as conn:
        return manual.read_manual_snapshot(conn)


@router.post("/accounts")
def create_account(body: ManualAccountBody) -> dict[str, Any]:
    try:
        return manual.save_manual_account(body.name, body.institution)
    except manual.ManualInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/accounts/{account_id}")
def update_account(account_id: str, body: ManualAccountBody) -> dict[str, Any]:
    try:
        return manual.save_manual_account(body.name, body.institution, account_id=account_id)
    except manual.ManualInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/accounts/{account_id}")
def delete_account(account_id: str) -> dict[str, Any]:
    deleted = manual.delete_manual_account(account_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Account not found.")
    return {"deleted": True, "id": account_id}


@router.post("/holdings")
def create_holding(body: ManualHoldingBody) -> dict[str, Any]:
    try:
        return manual.save_manual_holding(
            account_id=body.account_id,
            symbol=body.symbol,
            description=body.description,
            quantity=body.quantity,
            cash_equivalent=body.cash_equivalent,
            quote_symbol=body.quote_symbol,
            manual_value=body.manual_value,
            manual_as_of=body.manual_as_of,
            cost_basis=body.cost_basis,
            acquired_date=body.acquired_date,
        )
    except manual.ManualInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/holdings/{holding_id}")
def update_holding(holding_id: str, body: ManualHoldingBody) -> dict[str, Any]:
    try:
        return manual.save_manual_holding(
            account_id=body.account_id,
            symbol=body.symbol,
            description=body.description,
            quantity=body.quantity,
            cash_equivalent=body.cash_equivalent,
            quote_symbol=body.quote_symbol,
            manual_value=body.manual_value,
            manual_as_of=body.manual_as_of,
            cost_basis=body.cost_basis,
            acquired_date=body.acquired_date,
            holding_id=holding_id,
        )
    except manual.ManualInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/holdings/{holding_id}")
def delete_holding(holding_id: str) -> dict[str, Any]:
    deleted = manual.delete_manual_holding(holding_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Holding not found.")
    return {"deleted": True, "id": holding_id}
