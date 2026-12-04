"""搬迁完成确认 ↔ 隐患点保护交割 的跨模块流程规则。

业务不变量（对应 MV-632 / HH-331 / HH-332 场景）：

1. 搬迁完成确认按批次幂等。提交回包断开后回到工作台“继续原申请”，
   重复确认只能认回先前办理的那一份确认结果与原确认时间，不重复出具凭单。
2. 每一次完成确认生成同一笔《隐患点保护交割凭单》，凭单的登记范围
   （住户、时间、安置地点）在出具时冻结；后续补到的家庭另开新凭单，
   不修改原凭单登记过的住户、时间及安置地点。
3. 隐患点办理保护交割时，只能解除凭单确认范围内、且确有真实安置去向
   与签收回执的家庭的保护责任；仍在途中的家庭继续留在保护册，
   并说明留在册原因、保持跟进。
"""
from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from app.store import store

VOUCHER_MODULE = "protection_voucher"
BATCH_MODULE = "relocate_record"
HAZARD_MODULE = "hazard_point"

CONFIRM_ACTION = "完成确认"
HANDOVER_ACTION = "保护交割"

VOUCHER_PENDING = "待交割"
VOUCHER_DONE = "已交割"
FAMILY_SIGNED = "已签收"
PROTECTION_RELEASED = "已交割解除"
PROTECTION_ACTIVE = "在册保护"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def batch_code(batch: dict[str, Any]) -> str:
    return str(batch.get("搬迁编号") or "").strip()


def family_orders(batch: dict[str, Any]) -> list[dict[str, Any]]:
    orders = batch.get("家庭单")
    return orders if isinstance(orders, list) else []


def is_family_signed(family: dict[str, Any]) -> bool:
    """真实安置签收：状态已签收，且有原签收时间与真实安置地点。"""
    return (
        str(family.get("签收状态") or "") == FAMILY_SIGNED
        and bool(str(family.get("签收时间") or "").strip())
        and bool(str(family.get("安置地点") or "").strip())
        and not str(family.get("安置地点") or "").startswith("计划")
    )


def signed_families(batch: dict[str, Any]) -> list[dict[str, Any]]:
    return [f for f in family_orders(batch) if is_family_signed(f)]


def confirmation_list(batch: dict[str, Any]) -> list[dict[str, Any]]:
    records = batch.get("确认记录")
    return records if isinstance(records, list) else []


def event_list(batch: dict[str, Any]) -> list[dict[str, Any]]:
    events = batch.get("流程事件")
    return events if isinstance(events, list) else []


def remaining_reason(family: dict[str, Any]) -> str:
    """仍留在隐患点保护册的原因（用于交割说明与工作台展示）。"""
    code = family.get("家庭编号", "")
    if str(family.get("签收状态") or "") == "途中" or "途中" in str(family.get("到达状态") or ""):
        note = str(family.get("跟进说明") or "").strip()
        return (
            f"{code} 仍在搬迁途中，尚未到达安置点、没有真实入住去向与签收回执，"
            f"不满足解除保护责任条件，继续在册保护并跟进。{note}".strip()
        )
    if not is_family_signed(family):
        return f"{code} 尚未完成安置签收，无真实安置去向与原回执，保护责任继续保留。"
    return f"{code} 不在本笔凭单确认范围内，按凭单范围交割原则继续在册保护。"


def voucher_scope_snapshot(families: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """冻结凭单登记范围：只拷贝登记时的住户、回执时间与安置地点。"""
    return [
        {
            "家庭编号": f.get("家庭编号", ""),
            "户主": f.get("户主", ""),
            "家庭人数": f.get("人数", ""),
            "安置地点": f.get("安置地点", ""),
            "签收回执编号": f.get("签收回执编号", ""),
            "签收时间": f.get("签收时间", ""),
        }
        for f in families
    ]


def build_confirmation(
    *,
    batch: dict[str, Any],
    scope_families: list[dict[str, Any]],
    seq: int,
    at: str,
    operator: str,
    request_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """出具一份完成确认及其同一笔保护交割凭单（尚未交割）。"""
    code = batch_code(batch) or f"BATCH-{batch.get('id')}"
    confirm_no = f"QR-{code}-{seq:02d}"
    voucher_no = f"JG-{code}-{seq:02d}"
    scope = voucher_scope_snapshot(scope_families)
    scope_codes = [item["家庭编号"] for item in scope]

    confirmation = {
        "确认编号": confirm_no,
        "请求编号": request_id or f"REQ-{confirm_no}",
        "状态": "已确认",
        "确认时间": at,
        "经办人": operator or str(batch.get("负责人") or "安置经办人"),
        "批次编号": code,
        "隐患点编号": batch.get("隐患点", ""),
        "确认范围": scope_codes,
        "签收回执": [
            {
                "家庭编号": item["家庭编号"],
                "回执编号": item["签收回执编号"],
                "签收时间": item["签收时间"],
                "安置地点": item["安置地点"],
            }
            for item in scope
        ],
        "凭单编号": voucher_no,
        "交割状态": VOUCHER_PENDING,
        "重复认回": False,
    }

    all_families = family_orders(batch)
    leave_register = [
        {
            "家庭编号": f.get("家庭编号", ""),
            "户主": f.get("户主", ""),
            "原因": remaining_reason(f),
        }
        for f in all_families
        if f.get("家庭编号") not in scope_codes
    ]

    voucher = {
        "id": next_voucher_id(),
        "凭单编号": voucher_no,
        "凭单类型": "隐患点保护交割凭单",
        "批次编号": code,
        "批次名称": batch.get("批次名称", ""),
        "隐患点编号": batch.get("隐患点", ""),
        "状态": VOUCHER_PENDING,
        "出具时间": at,
        "登记时间": at,
        "出具经办人": confirmation["经办人"],
        # 登记范围一经出具即冻结：后续补到家庭、改地址都不改写本快照。
        "登记范围": scope,
        "范围户数": len(scope),
        "交割范围": [],
        "交割时间": "",
        "交割经办人": "",
        "交割说明": "",
        "留册家庭": leave_register,
        "冻结说明": "本凭单登记的住户、登记时间与安置地点已冻结；后续补到的家庭另开新凭单办理交割。",
        "流程记录": [
            {"时间": at, "动作": "凭单出具", "操作人": confirmation["经办人"],
             "说明": f"搬迁完成确认 {confirm_no} 出具同一笔凭单，登记范围：{'、'.join(scope_codes)}"}
        ],
    }
    return confirmation, voucher


def next_voucher_id() -> int:
    rows = store.rows(VOUCHER_MODULE)
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def find_voucher(voucher_no: str) -> dict[str, Any] | None:
    return next(
        (v for v in store.rows(VOUCHER_MODULE) if v.get("凭单编号") == voucher_no),
        None,
    )


def vouchers_for_hazard(hazard_code: str) -> list[dict[str, Any]]:
    return [
        v for v in store.rows(VOUCHER_MODULE)
        if v.get("隐患点编号") == hazard_code
    ]


def vouchers_for_batch(code: str) -> list[dict[str, Any]]:
    return [
        v for v in store.rows(VOUCHER_MODULE)
        if v.get("批次编号") == code
    ]


def replay_message(confirmation: dict[str, Any]) -> str:
    return (
        f"完成确认 {confirmation['确认编号']} 已办理，首次确认时间 "
        f"{confirmation['确认时间']}；本次重复请求只认回先前一份结果与原时间，"
        f"对应凭单 {confirmation['凭单编号']} 不重复出具。"
    )


def handover_message(voucher: dict[str, Any], released: list[str], remaining: list[str]) -> str:
    parts = [
        f"凭单 {voucher['凭单编号']} 已办理保护交割（交割时间 {voucher.get('交割时间') or ''}）",
        f"按凭单确认范围解除保护责任：{'、'.join(released) or '无'}",
    ]
    if remaining:
        parts.append(f"仍留在隐患点保护册：{'、'.join(remaining)}（途中户需继续跟进）")
    return "；".join(parts)
