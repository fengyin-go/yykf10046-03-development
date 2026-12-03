"""遮蔽试算专用接口：凭单创建、模型回执关联核对、人工复核领取/交回、位置更正与补算。

与通用资源路由分开，是因为遮蔽试算的每个动作都带多字段关联核对，不属于通用
{module}/{id}/actions 的单动作分派模型。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.masking import (
    INBOX_MODULE,
    REVIEW_MODULE,
    VOUCHER_MODULE,
    _now,
    masking_service,
)
from app.store import store

router = APIRouter(prefix="/api/masking", tags=["遮蔽试算"])


class Result(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None
    data: dict[str, Any] | None = None


class CreateVoucherPayload(BaseModel):
    case_id: int
    occurrence_index: int = Field(ge=1)
    operator: str = "质检员"


class CorrectPositionPayload(BaseModel):
    entity_id: int
    new_occurrence_index: int = Field(ge=1)
    operator: str = "提取人员"


class ReceiptPayload(BaseModel):
    voucher_id: int
    request_id: str
    masked_span: str
    mask_start: int
    mask_end: int
    case_text: str
    masked_category: str
    masked_score: float
    operator: str = "模型服务"


class ClaimPayload(BaseModel):
    voucher_id: int
    reviewer: str
    operator: str | None = None


class ReviewSubmitPayload(BaseModel):
    voucher_id: int
    record: str
    operator: str | None = None


class VoucherIdPayload(BaseModel):
    voucher_id: int
    operator: str | None = None


class InboxCreatePayload(BaseModel):
    """测试/恢复通道：登记一笔模型端并未收件的待办（不会出现在模型收件簿）。"""
    voucher_id: int
    request_id: str
    note: str = "模型端未收到该申请"


@router.get("/cases")
def masking_cases() -> dict[str, Any]:
    return {"items": masking_service.list_cases()}


@router.get("/cases/{case_id}")
def masking_case_detail(case_id: int) -> dict[str, Any]:
    detail = masking_service.get_case_detail(case_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"案例 {case_id} 不存在或不支持遮蔽试算")
    return detail


@router.get("/vouchers", response_model=dict)
def list_vouchers(case_id: int | None = None) -> dict[str, Any]:
    rows = masking_service.list_vouchers(case_id)
    return {"items": rows, "total": len(rows)}


@router.get("/vouchers/{voucher_id}")
def get_voucher(voucher_id: int) -> dict[str, Any]:
    voucher = masking_service.get_voucher(voucher_id)
    if voucher is None:
        raise HTTPException(status_code=404, detail=f"凭单 {voucher_id} 不存在或已归档")
    reviews = masking_service.list_reviews(voucher_id)
    inbox = [
        row for row in masking_service.list_inbox()
        if row.get("voucher_id") == voucher_id
    ]
    return {"voucher": voucher, "reviews": reviews, "inbox": inbox}


@router.post("/vouchers", response_model=Result)
def create_voucher(payload: CreateVoucherPayload) -> Result:
    entry, message = masking_service.create_voucher(
        payload.case_id, payload.occurrence_index, payload.operator)
    return Result(ok=entry is not None, message=message, entry=entry)


@router.post("/correct-position", response_model=Result)
def correct_position(payload: CorrectPositionPayload) -> Result:
    entry, message = masking_service.correct_position(
        payload.entity_id, payload.new_occurrence_index, payload.operator)
    return Result(ok=entry is not None, message=message, entry=entry)


@router.post("/receipts", response_model=Result)
def submit_receipt(payload: ReceiptPayload) -> Result:
    entry, message = masking_service.submit_receipt(
        payload.voucher_id,
        payload.request_id,
        payload.masked_span,
        payload.mask_start,
        payload.mask_end,
        payload.case_text,
        payload.masked_category,
        payload.masked_score,
        payload.operator,
    )
    return Result(ok=entry is not None and entry.get("status") == "已完成",
                  message=message, entry=entry)


@router.post("/rework", response_model=Result)
def request_rework(payload: VoucherIdPayload) -> Result:
    entry, message = masking_service.request_rework(payload.voucher_id, payload.operator or "质检员")
    return Result(ok=entry is not None, message=message, entry=entry)


@router.post("/reviews/claim", response_model=Result)
def claim_review(payload: ClaimPayload) -> Result:
    entry, message = masking_service.claim_review(
        payload.voucher_id, payload.reviewer, payload.operator)
    return Result(ok=entry is not None, message=message, entry=entry)


@router.post("/reviews/submit", response_model=Result)
def submit_review(payload: ReviewSubmitPayload) -> Result:
    entry, message = masking_service.submit_review(
        payload.voucher_id, payload.record, payload.operator)
    return Result(ok=entry is not None, message=message, entry=entry)


@router.post("/reviews/withdraw", response_model=Result)
def withdraw_review(payload: VoucherIdPayload) -> Result:
    entry, message = masking_service.withdraw_review(payload.voucher_id, payload.operator)
    return Result(ok=entry is not None, message=message, entry=entry)


@router.get("/reviews")
def list_reviews(voucher_id: int | None = None) -> dict[str, Any]:
    rows = masking_service.list_reviews(voucher_id)
    return {"items": rows, "total": len(rows)}


@router.get("/inbox")
def list_inbox(request_id: str | None = None) -> dict[str, Any]:
    rows = masking_service.list_inbox(request_id)
    return {"items": rows, "total": len(rows)}


@router.post("/inbox/pending", response_model=Result)
def register_undelivered_pending(payload: InboxCreatePayload) -> Result:
    """另造一笔模型端并未收件的待办：在相同的更正窗口核对复核不能采用无证凭单。

    该待办只登记为一条独立待办说明，不写入模型收件簿，因此任何携带它的回执
    都无法通过 request_id 关联核对，凭单会留待补算。
    """
    voucher = masking_service.get_voucher(payload.voucher_id)
    if voucher is None:
        raise HTTPException(status_code=404, detail=f"凭单 {payload.voucher_id} 不存在或已归档")
    with store.edit(VOUCHER_MODULE):
        voucher["timeline"].append({
            "at": _now(),
            "event": "登记模型端未收件待办",
            "detail": f"请求编号 {payload.request_id}；{payload.note}；"
                      "收件簿无此申请，补齐依据前相关凭单不可采用",
            "operator": "系统",
        })
    return Result(
        ok=True,
        message="已登记模型端未收件待办；该请求不在收件簿，回执无法通过关联核对",
        data={"request_id": payload.request_id, "inbox_record": None},
    )


@router.get("/predictions/{case_no}")
def original_prediction(case_no: str) -> dict[str, Any]:
    """第一次评分返回后查询原预测，核对类别和分数未因试算改变。"""
    prediction = masking_service.original_prediction_unchanged(case_no)
    if prediction is None:
        raise HTTPException(status_code=404, detail=f"案例 {case_no} 无预测记录")
    return prediction
