"""避让搬迁领域服务。

除通用登记/状态动作外，本模块承载 MV-632 场景的“搬迁完成确认”流程：
按家庭单核对真实签收，出具完成确认与同一笔隐患点保护交割凭单；
提交回包断开后重复调用只认回先前一份结果与原时间（幂等恢复）。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.flow import (
    BATCH_MODULE,
    CONFIRM_ACTION,
    VOUCHER_MODULE,
    build_confirmation,
    batch_code,
    confirmation_list,
    event_list,
    family_orders,
    is_family_signed,
    now_text,
    replay_message,
    signed_families,
    vouchers_for_batch,
)
from app.store import store

# 旧入口在带家庭单的流程批次上并入完成确认，避免两条路径把批次状态改出矛盾。
_LEGACY_ROUTED_ACTIONS = {"完成搬迁", "安置确认"}


def clean_destination(text: str) -> str:
    """去掉计划安置说明的括号注记，得到可登记的真实/目标安置地点。"""
    value = str(text or "").strip()
    for marker in ("（计划安置", "(计划安置", "（计划", "(计划"):
        if marker in value:
            value = value.split(marker)[0].rstrip("（(").strip()
    return value or str(text or "").strip()


class RelocateRecordService(BaseModuleService):
    MODULE = "relocate_record"
    ENTITY = "搬迁档案"
    OPERATION_TERM = "登记搬迁"
    ACTION_HOLD = None
    LIST_FIELDS = ["隐患点", "受威胁户数", "受威胁人数", "搬迁进度", "安置地点", "负责人", "登记日期", "备注说明"]
    REQUIRED_FIELDS = ["隐患点", "受威胁户数", "受威胁人数"]
    STATUS_ORDER = ["待搬迁", "搬迁中", "已搬迁", "返回居住", "已安置"]
    ACTION_RULES = {"登记搬迁": "搬迁中", "更新进度": "已搬迁", "完成搬迁": "返回居住", "安置确认": "已安置"}
    NEGATIVE_ACTIONS = []

    # ── 通用动作分派 ──────────────────────────────────────────────

    def run_action(self, entry_id: int, action: str, payload: Any | None = None):
        action = (action or "").strip()
        batch = self.get_entry(entry_id)
        workflow_batch = bool(batch and family_orders(batch))
        if action == CONFIRM_ACTION or (workflow_batch and action in _LEGACY_ROUTED_ACTIONS):
            request_id = getattr(payload, "request_id", None) if payload is not None else None
            operator = getattr(payload, "operator", None) if payload is not None else None
            result, error = self.confirm_completion(
                entry_id, request_id=request_id, operator=operator
            )
            if result is None:
                return None, error
            message = result["message"]
            if action != CONFIRM_ACTION:
                message += f"（「{action}」入口已按搬迁完成确认办理）"
            return result["batch"], message
        return super().run_action(entry_id, action, payload)

    # ── 完成确认（失败恢复 / 幂等） ──────────────────────────────

    def completion_state(self, entry_id: int) -> dict[str, Any] | None:
        batch = self.get_entry(entry_id)
        if batch is None:
            return None
        code = batch_code(batch)
        families = family_orders(batch)
        confs = confirmation_list(batch)
        return {
            "batch": batch,
            "搬迁编号": code,
            "家庭单": families,
            "确认记录": confs,
            "凭单": vouchers_for_batch(code),
            "最近确认": confs[-1] if confs else None,
            "全部签收": bool(families) and all(is_family_signed(f) for f in families),
        }

    def confirm_completion(
        self,
        entry_id: int,
        request_id: str | None = None,
        operator: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """办理（或接续/重复认回）批次完成确认。

        返回 ``(result, error)``：成功时 result 含 batch/confirmation/voucher/replayed。
        """
        with store.transaction(BATCH_MODULE, VOUCHER_MODULE) as (_db, snapshots):
            batches = snapshots[BATCH_MODULE]
            vouchers = snapshots[VOUCHER_MODULE]
            batch = next(
                (row for row in batches if int(row.get("id", 0)) == int(entry_id)),
                None,
            )
            if batch is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            code = batch_code(batch)
            if not code:
                return None, "该搬迁档案没有搬迁编号（如 MV-632），不能办理完成确认"

            op = (operator or "").strip() or str(batch.get("负责人") or "安置经办人")
            confs = confirmation_list(batch)
            request_id = (request_id or "").strip() or None

            # 1) 同一请求号重试：直接认回首次办理的那一份。
            if request_id:
                for conf in confs:
                    if conf.get("请求编号") == request_id:
                        voucher = self._voucher_in(vouchers, conf.get("凭单编号"))
                        return self._replay(batch, conf, voucher)

            signed = signed_families(batch)
            covered = {
                code_family
                for conf in confs
                for code_family in conf.get("确认范围", [])
            }
            new_scope = [f for f in signed if f.get("家庭编号") not in covered]

            # 2) 已签收范围没有新增：这是回包丢失后的重复确认，
            #    只认回先前一份结果与原时间，不再生成确认/凭单。
            if not new_scope:
                if confs:
                    conf = confs[-1]
                    voucher = self._voucher_in(vouchers, conf.get("凭单编号"))
                    return self._replay(batch, conf, voucher)
                return None, "暂不能完成确认：该批次还没有任何家庭完成真实安置签收"

            # 3) 首次办理（或后续补到家庭后的新确认）：
            #    追加一份确认并出具同一笔凭单，登记范围随凭单冻结。
            at = now_text()
            seq = len(confs) + 1
            conf, voucher = build_confirmation(
                batch=batch,
                scope_families=new_scope,
                seq=seq,
                at=at,
                operator=op,
                request_id=request_id or "",
            )
            confs.append(conf)
            batch["确认记录"] = confs
            # 同一笔凭单必须进入同一事务的凭单快照，随确认一起落库。
            vouchers.append(voucher)
            events = event_list(batch)
            events.append({
                "时间": at, "类型": CONFIRM_ACTION, "操作人": op,
                "内容": (
                    f"出具 {conf['确认编号']} 与隐患点保护交割凭单 {voucher['凭单编号']}，"
                    f"确认范围：{'、'.join(conf['确认范围'])}"
                ),
            })
            batch["流程事件"] = events
            self._refresh_progress(batch)

            return {
                "ok": True,
                "replayed": False,
                "message": (
                    f"完成确认 {conf['确认编号']} 已办理，确认时间 {at}；"
                    f"同步出具隐患点保护交割凭单 {voucher['凭单编号']}，"
                    f"登记范围：{'、'.join(conf['确认范围'])}。"
                ),
                "batch": batch,
                "confirmation": conf,
                "voucher": voucher,
            }, ""

    # ── 家庭单补登签收（后续补到的一户） ─────────────────────────

    def sign_family(
        self,
        entry_id: int,
        family_code: str,
        signed_at: str | None = None,
        operator: str | None = None,
        location: str | None = None,
        receipt_no: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            batch = store.find(self.MODULE, entry_id)
            if batch is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            family = next(
                (f for f in family_orders(batch) if f.get("家庭编号") == family_code),
                None,
            )
            if family is None:
                return None, f"家庭单 {family_code} 不属于搬迁批次 {batch_code(batch) or entry_id}"

            # 已有原签收：补登请求幂等认回原回执与原时间，不改写。
            if is_family_signed(family):
                return {
                    "ok": True,
                    "replayed": True,
                    "message": (
                        f"{family_code} 已签收，认回原回执 {family.get('签收回执编号')}"
                        f"（签收时间 {family.get('签收时间')}），不重复登记。"
                    ),
                    "batch": batch,
                    "family": family,
                }, ""

            at = (signed_at or "").strip() or now_text()
            op = (operator or "").strip() or str(batch.get("负责人") or "安置经办人")
            destination = clean_destination(location or family.get("安置地点", ""))
            receipt = (
                (receipt_no or "").strip()
                or f"AS-RCPT-{str(family_code).replace('HH-', '')}-{at[:10].replace('-', '')}"
            )
            family["签收状态"] = "已签收"
            family["到达状态"] = "已到"
            family["安置地点"] = destination
            family["签收时间"] = at
            family["签收经办人"] = op
            family["签收回执编号"] = receipt
            family["回执说明"] = f"{at} 到达安置点并现场核验后签收"
            family["跟进说明"] = ""

            events = event_list(batch)
            events.append({
                "时间": at, "类型": "补到签收", "操作人": op,
                "家庭编号": family_code,
                "内容": f"{family_code} 后续补到并完成签收，原回执 {receipt}，安置地点 {destination}",
            })
            batch["流程事件"] = events
            self._refresh_progress(batch)

            return {
                "ok": True,
                "replayed": False,
                "message": f"{family_code} 补到签收已登记，回执 {receipt}（{at}）；原凭单登记内容保持不变，如需交割请另行发起完成确认。",
                "batch": batch,
                "family": family,
            }, ""

    # ── 内部工具 ─────────────────────────────────────────────────

    @staticmethod
    def _voucher_in(vouchers: list[dict[str, Any]], voucher_no: Any) -> dict[str, Any] | None:
        return next((v for v in vouchers if v.get("凭单编号") == voucher_no), None)

    def _replay(
        self,
        batch: dict[str, Any],
        conf: dict[str, Any],
        voucher: dict[str, Any] | None,
    ) -> tuple[dict[str, Any], str]:
        message = replay_message(conf)
        if voucher and voucher.get("状态") == "已交割":
            message += f" 该凭单已由隐患点于 {voucher.get('交割时间')} 办理交割。"
        return {
            "ok": True,
            "replayed": True,
            "message": message,
            "batch": batch,
            "confirmation": conf,
            "voucher": voucher,
        }, ""

    @staticmethod
    def _refresh_progress(batch: dict[str, Any]) -> None:
        families = family_orders(batch)
        signed = signed_families(batch)
        total = len(families)
        confirmed = len(confirmation_list(batch))
        if total and len(signed) == total:
            batch["搬迁进度"] = f"{len(signed)}/{total} 户已全部签收安置"
            batch["status"] = "已安置"
            batch["pending"] = False
        else:
            batch["搬迁进度"] = (
                f"{len(signed)}/{total} 户已签收（已办理完成确认 {confirmed} 笔）"
            )
            batch["status"] = "搬迁中"
            batch["pending"] = True
