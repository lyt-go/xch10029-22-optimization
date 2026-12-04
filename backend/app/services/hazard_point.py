"""隐患点登记领域服务。

除通用登记/状态动作外，承载“隐患点保护交割”流程：
使用搬迁完成确认出具的同一笔《隐患点保护交割凭单》办理保护对象交割，
只解除凭单登记范围内且有真实安置去向的家庭；在途家庭继续留在保护册
并说明原因，搬迁侧确认状态与隐患点责任在同一事务内同步。
"""
from __future__ import annotations

import copy
from typing import Any

from app.services.base import BaseModuleService
from app.services.flow import (
    BATCH_MODULE,
    HANDOVER_ACTION,
    HAZARD_MODULE,
    PROTECTION_ACTIVE,
    PROTECTION_RELEASED,
    VOUCHER_DONE,
    VOUCHER_MODULE,
    VOUCHER_PENDING,
    batch_code,
    confirmation_list,
    event_list,
    family_orders,
    handover_message,
    is_family_signed,
    now_text,
    remaining_reason,
    vouchers_for_hazard,
)
from app.store import store


class HazardPointService(BaseModuleService):
    MODULE = "hazard_point"
    ENTITY = "隐患点"
    OPERATION_TERM = "确认登记"
    ACTION_HOLD = None
    LIST_FIELDS = ["隐患点编号", "灾害类型", "地理位置", "威胁对象", "风险等级", "登记人", "登记日期", "备注说明"]
    REQUIRED_FIELDS = ["隐患点编号", "灾害类型", "地理位置"]
    STATUS_ORDER = ["待登记", "已登记", "监测中", "已消除", "已注销"]
    ACTION_RULES = {"确认登记": "已登记", "开始监测": "监测中", "标记消除": "已消除", "申请注销": "已注销"}
    NEGATIVE_ACTIONS = []

    # ── 通用动作分派 ──────────────────────────────────────────────

    def run_action(self, entry_id: int, action: str, payload: Any | None = None):
        action = (action or "").strip()
        if action == HANDOVER_ACTION:
            voucher_no = getattr(payload, "voucher_no", None) if payload is not None else None
            operator = getattr(payload, "operator", None) if payload is not None else None
            remark = getattr(payload, "remark", None) if payload is not None else None
            result, error = self.perform_handover(
                entry_id, voucher_no=voucher_no, operator=operator, remark=remark
            )
            if result is None:
                return None, error
            return result["hazard"], result["message"]
        return super().run_action(entry_id, action, payload)

    # ── 保护对象与凭单视图 ───────────────────────────────────────

    def protection_state(self, entry_id: int) -> dict[str, Any] | None:
        hp = self.get_entry(entry_id)
        if hp is None:
            return None
        return {
            "hazard_point": hp,
            "隐患点编号": hp.get("隐患点编号", ""),
            "保护对象": hp.get("保护对象", []),
            "凭单": vouchers_for_hazard(str(hp.get("隐患点编号") or "")),
        }

    def protection_overview(self) -> list[dict[str, Any]]:
        """全部隐患点的保护责任与凭单概览，供隐患点工作台一次性刷新。"""
        overview = []
        for hp in store.rows(self.MODULE):
            code = str(hp.get("隐患点编号") or "")
            objects = hp.get("保护对象", []) if isinstance(hp.get("保护对象"), list) else []
            overview.append({
                "id": hp.get("id"),
                "隐患点编号": code,
                "地理位置": hp.get("地理位置", ""),
                "保护对象": objects,
                "已解除户数": sum(1 for o in objects if o.get("保护状态") == PROTECTION_RELEASED),
                "在册户数": sum(1 for o in objects if o.get("保护状态") == PROTECTION_ACTIVE),
                "凭单": vouchers_for_hazard(code),
            })
        return overview

    # ── 保护交割（凭单驱动，范围受限） ───────────────────────────

    def perform_handover(
        self,
        hazard_id: int,
        voucher_no: str | None = None,
        operator: str | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.transaction(HAZARD_MODULE, VOUCHER_MODULE, BATCH_MODULE) as (_db, snap):
            hazards = snap[HAZARD_MODULE]
            vouchers = snap[VOUCHER_MODULE]
            batches = snap[BATCH_MODULE]

            hp = next(
                (row for row in hazards if int(row.get("id", 0)) == int(hazard_id)),
                None,
            )
            if hp is None:
                return None, f"{self.ENTITY} {hazard_id} 不存在或已归档"
            hp_code = str(hp.get("隐患点编号") or "")

            voucher = self._select_voucher(vouchers, hp_code, voucher_no)
            if voucher is None:
                if voucher_no:
                    return None, f"保护交割凭单 {voucher_no} 不存在"
                if vouchers_for_hazard(hp_code):
                    return None, f"隐患点 {hp_code} 没有待交割的凭单（最近凭单均已交割）"
                return None, f"隐患点 {hp_code} 还没有搬迁完成确认出具的保护交割凭单"

            if voucher.get("隐患点编号") != hp_code:
                return None, (
                    f"凭单 {voucher.get('凭单编号')} 属于隐患点 "
                    f"{voucher.get('隐患点编号')}，与当前隐患点 {hp_code} 不匹配"
                )

            # 已交割凭单重复办理：幂等认回原交割记录与原时间。
            if voucher.get("状态") == VOUCHER_DONE:
                released = [item["家庭编号"] for item in voucher.get("交割范围", voucher.get("登记范围", []))]
                remaining = [
                    str(o.get("家庭编号"))
                    for o in hp.get("保护对象", [])
                    if isinstance(o, dict) and o.get("保护状态") == PROTECTION_ACTIVE
                ]
                message = handover_message(voucher, released, remaining)
                return {
                    "ok": True,
                    "replayed": True,
                    "message": message + " 该凭单已交割，重复办理认回原交割记录与原时间。",
                    "hazard": hp,
                    "voucher": voucher,
                    "released": released,
                    "remaining": remaining,
                }, ""

            scope = voucher.get("登记范围", [])
            if not scope:
                return None, f"凭单 {voucher.get('凭单编号')} 登记范围为空，不能办理交割"

            batch = next(
                (b for b in batches if batch_code(b) == voucher.get("批次编号")),
                None,
            )
            family_map = {f.get("家庭编号"): f for f in family_orders(batch)} if batch else {}

            # 硬规则：只能解除有真实安置去向与签收回执的保护责任。
            for item in scope:
                code = item.get("家庭编号")
                family = family_map.get(code)
                if family is None or not is_family_signed(family):
                    return None, (
                        f"凭单范围中的 {code} 缺少真实安置去向或签收回执，"
                        "按规则不能解除保护责任，请先在搬迁侧完成签收"
                    )

            at = now_text()
            op = (operator or "").strip() or str(hp.get("登记人") or "点位经办人")
            note = (remark or "").strip()
            released_codes = [str(item.get("家庭编号")) for item in scope]
            current_scope = set(released_codes)

            # 此前已由其他凭单交割解除的家庭：后续凭单不得把它们改回在册。
            prior_released: dict[str, dict[str, Any]] = {}
            for other in vouchers:
                if other.get("凭单编号") == voucher.get("凭单编号"):
                    continue
                if other.get("状态") == VOUCHER_DONE:
                    for item in other.get("交割范围") or other.get("登记范围") or []:
                        prior_released[str(item.get("家庭编号"))] = other

            # 1) 用关联家庭单更新隐患点保护对象（累计投影，只动本笔范围与仍在册户）。
            objects = hp.setdefault("保护对象", [])
            object_map = {
                o.get("家庭编号"): o for o in objects if isinstance(o, dict)
            }
            for item in scope:
                code = str(item.get("家庭编号"))
                obj = object_map.get(code)
                if obj is None:
                    obj = {"家庭编号": code, "户主": item.get("户主", "")}
                    objects.append(obj)
                    object_map[code] = obj
                obj.update({
                    "保护状态": PROTECTION_RELEASED,
                    "交割凭单": voucher["凭单编号"],
                    "交割时间": at,
                    "安置去向": item.get("安置地点", ""),
                    "保护责任": f"已凭 {voucher['凭单编号']} 办理保护交割，解除该户隐患点保护责任",
                })

            remaining_codes: list[str] = []
            batch_families = family_orders(batch) if batch else []
            for family in batch_families:
                code = str(family.get("家庭编号"))
                if code in current_scope:
                    continue
                obj = object_map.get(code)
                if code in prior_released:
                    # 已被更早的凭单解除：保持原交割记录，绝不降级回在册。
                    prior_voucher = prior_released[code]
                    if obj is None:
                        obj = {"家庭编号": code, "户主": family.get("户主", "")}
                        objects.append(obj)
                        object_map[code] = obj
                    if obj.get("保护状态") != PROTECTION_RELEASED:
                        prior_item = next(
                            (i for i in (prior_voucher.get("交割范围") or prior_voucher.get("登记范围") or [])
                             if str(i.get("家庭编号")) == code),
                            {},
                        )
                        obj.update({
                            "保护状态": PROTECTION_RELEASED,
                            "交割凭单": prior_voucher.get("凭单编号", ""),
                            "交割时间": prior_voucher.get("交割时间", ""),
                            "安置去向": prior_item.get("安置地点") or family.get("安置地点", ""),
                            "保护责任": f"已凭 {prior_voucher.get('凭单编号')} 办理保护交割，解除该户隐患点保护责任",
                        })
                    continue
                # 不在任何已交割凭单范围：仍在册，写明原因并继续跟进。
                remaining_codes.append(code)
                if obj is None:
                    obj = {
                        "家庭编号": code,
                        "户主": family.get("户主", ""),
                        "家庭人数": family.get("人数", ""),
                    }
                    objects.append(obj)
                    object_map[code] = obj
                obj.update({
                    "保护状态": PROTECTION_ACTIVE,
                    "交割凭单": "",
                    "交割时间": "",
                    "安置去向": family.get("安置地点", ""),
                    "保护责任": remaining_reason(family),
                })

            # 2) 凭单执行交割；登记范围快照保持不动，只写交割结果。
            if note:
                delivery_note = note
            elif remaining_codes:
                delivery_note = (
                    f"按凭单登记范围交割 {len(scope)} 户，仅解除 "
                    f"{'、'.join(released_codes)} 的保护责任；"
                    f"其余仍在册家庭：{'、'.join(remaining_codes)}（按家庭单状态保留并跟进）。"
                )
            else:
                delivery_note = (
                    f"按凭单登记范围交割 {len(scope)} 户，"
                    f"{'、'.join(released_codes)} 的保护责任全部解除；"
                    "本批次家庭均已有对应交割凭单，无继续在册对象。"
                )
            voucher["状态"] = VOUCHER_DONE
            voucher["交割时间"] = at
            voucher["交割经办人"] = op
            voucher["交割范围"] = copy.deepcopy(scope)
            voucher["交割说明"] = delivery_note
            voucher.setdefault("流程记录", []).append({
                "时间": at, "动作": HANDOVER_ACTION, "操作人": op,
                "说明": delivery_note,
            })

            hp["最近交割凭单"] = voucher["凭单编号"]
            hp["最近交割时间"] = at

            # 3) 回写搬迁侧确认的交割状态与流程事件，保持两边一致。
            if batch is not None:
                for conf in confirmation_list(batch):
                    if conf.get("凭单编号") == voucher["凭单编号"]:
                        conf["交割状态"] = VOUCHER_DONE
                        conf["交割时间"] = at
                events = event_list(batch)
                events.append({
                    "时间": at, "类型": HANDOVER_ACTION, "操作人": op,
                    "凭单编号": voucher["凭单编号"],
                    "内容": (
                        f"隐患点凭 {voucher['凭单编号']} 交割 "
                        f"{'、'.join(released_codes)}；仍在册 "
                        f"{'、'.join(remaining_codes) or '无'}"
                    ),
                })
                batch["流程事件"] = events

            message = handover_message(voucher, released_codes, remaining_codes)
            return {
                "ok": True,
                "replayed": False,
                "message": message,
                "hazard": hp,
                "voucher": voucher,
                "released": released_codes,
                "remaining": remaining_codes,
            }, ""

    @staticmethod
    def _select_voucher(
        vouchers: list[dict[str, Any]],
        hp_code: str,
        voucher_no: str | None,
    ) -> dict[str, Any] | None:
        if voucher_no:
            return next((v for v in vouchers if v.get("凭单编号") == voucher_no), None)
        pending = [v for v in vouchers if v.get("隐患点编号") == hp_code and v.get("状态") == VOUCHER_PENDING]
        if pending:
            return pending[-1]
        mine = [v for v in vouchers if v.get("隐患点编号") == hp_code]
        return mine[-1] if mine else None
