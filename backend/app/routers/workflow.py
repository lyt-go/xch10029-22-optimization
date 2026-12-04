"""搬迁完成确认 ↔ 隐患点保护交割 流程接口。

这些端点把两条业务线串成同一笔单据链：

- ``GET  /api/relocate_record/{id}/completion``      搬迁页恢复视图（家庭单/确认/凭单）
- ``POST /api/relocate_record/{id}/completion/confirm``  发起/继续完成确认（幂等）
- ``POST /api/relocate_record/{id}/completion/resume``   回包断开后继续原申请（同义）
- ``POST /api/relocate_record/{id}/complete``             完成确认别名
- ``POST /api/relocate_record/{id}/families/{code}/sign`` 后续补到家庭的签收登记
- ``GET  /api/hazard_point/{id}/protection``         隐患点保护对象与凭单视图
- ``POST /api/hazard_point/{id}/handover``           凭单驱动的保护交割
- ``POST /api/hazard_point/{id}/protect-handover``   保护交割别名
- ``GET  /api/protection-vouchers``                  凭单清单（可按批次/隐患点/状态过滤）

通用动作端点 ``POST /api/{module}/{id}/actions`` 同样支持
``完成确认`` 与 ``保护交割``，前端工作台按钮与脚本调用都走同一套领域规则。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.services import service_for
from app.services.flow import VOUCHER_MODULE
from app.store import store

router = APIRouter(prefix="/api", tags=["搬迁交割流程"])


class ConfirmPayload(BaseModel):
    request_id: str | None = None
    operator: str | None = None
    remark: str | None = None


class SignFamilyPayload(BaseModel):
    signed_at: str | None = None
    operator: str | None = None
    location: str | None = None
    receipt_no: str | None = None


class HandoverPayload(BaseModel):
    voucher_no: str | None = None
    operator: str | None = None
    remark: str | None = None


def _relocate_service():
    service = service_for("relocate_record")
    assert service is not None
    return service


def _hazard_service():
    service = service_for("hazard_point")
    assert service is not None
    return service


# ── 搬迁侧：完成确认与失败恢复 ─────────────────────────────────


@router.get("/relocate_record/{entry_id}/completion")
def get_completion(entry_id: int) -> dict[str, Any]:
    state = _relocate_service().completion_state(entry_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"搬迁档案 {entry_id} 不存在或已归档")
    return {"ok": True, **state}


@router.post("/relocate_record/{entry_id}/completion/confirm")
def confirm_completion(entry_id: int, payload: ConfirmPayload) -> dict[str, Any]:
    result, error = _relocate_service().confirm_completion(
        entry_id,
        request_id=payload.request_id,
        operator=payload.operator,
    )
    if result is None:
        return {"ok": False, "message": error}
    return result


@router.post("/relocate_record/{entry_id}/completion/resume")
def resume_completion(entry_id: int, payload: ConfirmPayload) -> dict[str, Any]:
    """回包丢失后回到搬迁页“继续原申请”：与确认同一幂等入口。"""
    result, error = _relocate_service().confirm_completion(
        entry_id,
        request_id=payload.request_id,
        operator=payload.operator,
    )
    if result is None:
        return {"ok": False, "message": error}
    result["resumed"] = True
    return result


@router.post("/relocate_record/{entry_id}/complete")
def complete_alias(entry_id: int, payload: ConfirmPayload) -> dict[str, Any]:
    return confirm_completion(entry_id, payload)


@router.post("/relocate_record/{entry_id}/families/{family_code}/sign")
def sign_family(
    entry_id: int, family_code: str, payload: SignFamilyPayload
) -> dict[str, Any]:
    result, error = _relocate_service().sign_family(
        entry_id,
        family_code,
        signed_at=payload.signed_at,
        operator=payload.operator,
        location=payload.location,
        receipt_no=payload.receipt_no,
    )
    if result is None:
        return {"ok": False, "message": error}
    return result


# ── 隐患点侧：保护对象与凭单交割 ───────────────────────────────


@router.get("/hazard_point/{entry_id}/protection")
def get_protection(entry_id: int) -> dict[str, Any]:
    state = _hazard_service().protection_state(entry_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"隐患点 {entry_id} 不存在或已注销")
    return {"ok": True, **state}


@router.get("/hazard-points/protection-overview")
def protection_overview() -> dict[str, Any]:
    return {"ok": True, "items": _hazard_service().protection_overview()}


@router.post("/hazard_point/{entry_id}/handover")
def handover(entry_id: int, payload: HandoverPayload) -> dict[str, Any]:
    result, error = _hazard_service().perform_handover(
        entry_id,
        voucher_no=payload.voucher_no,
        operator=payload.operator,
        remark=payload.remark,
    )
    if result is None:
        return {"ok": False, "message": error}
    return result


@router.post("/hazard_point/{entry_id}/protect-handover")
def protect_handover_alias(entry_id: int, payload: HandoverPayload) -> dict[str, Any]:
    return handover(entry_id, payload)


# ── 凭单清单（跨两边共用的同一笔单据） ─────────────────────────


@router.get("/protection-vouchers")
def list_protection_vouchers(
    batch: str | None = Query(default=None),
    hazard_point: str | None = Query(default=None),
    status: str | None = Query(default=None),
    voucher_no: str | None = Query(default=None),
) -> dict[str, Any]:
    items = store.rows(VOUCHER_MODULE)
    if batch:
        items = [v for v in items if v.get("批次编号") == batch]
    if hazard_point:
        items = [v for v in items if v.get("隐患点编号") == hazard_point]
    if status:
        items = [v for v in items if v.get("状态") == status]
    if voucher_no:
        items = [v for v in items if v.get("凭单编号") == voucher_no]
    return {"ok": True, "total": len(items), "items": items}
