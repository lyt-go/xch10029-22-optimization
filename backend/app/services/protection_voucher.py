"""隐患点保护交割凭单服务：凭单由搬迁完成确认出具，跨搬迁/隐患点两边共用。

凭单本身不提供通用状态动作，交割流转由 HazardPointService.perform_handover
按凭单登记范围办理；这里只提供统一列表/查询/登记骨架，便于工作台与接口复用。
"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ProtectionVoucherService(BaseModuleService):
    MODULE = "protection_voucher"
    ENTITY = "隐患点保护交割凭单"
    OPERATION_TERM = "出具交割凭单"
    ACTION_HOLD = None
    LIST_FIELDS = ["凭单编号", "凭单类型", "批次编号", "隐患点编号", "状态", "出具时间", "交割时间", "交割经办人"]
    REQUIRED_FIELDS = ["凭单编号", "批次编号", "隐患点编号"]
    STATUS_ORDER = ["待交割", "已交割"]
    ACTION_RULES = {}
    NEGATIVE_ACTIONS = []
