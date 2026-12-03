"""遮蔽试算领域服务。

质检员在实体提取页选中案例里的一个实体出现位置，由本服务生成「遮蔽复算凭单」，
把遮蔽请求交给模型服务并在模型收件簿留痕；模型回执晚到时，凭回执编号与原申请
关联核对后才允许写入遮蔽预测。凭单保留原预测类别与分数，两份输出材料齐全前不
得供归因复核采用。

关键约束：
- 凭单绑定的遮蔽位置取自创建当次用于评分的案例原文，之后提取人员更正当前提取
  位置不会改写凭单已锁定的位置，复核也不能悄悄换成使用当前位置的凭单。
- 回执必须能与原申请（请求编号、案例原文、同一遮蔽片段）对上，否则拒绝并留待补算。
- 人工复核只能凭已领取的凭单交回办理记录；无证凭单、材料不齐凭单一律拦下。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
import zlib

from app.store import store

# 模块 key
VOUCHER_MODULE = "masking_voucher"   # 遮蔽复算凭单
INBOX_MODULE = "masking_inbox"       # 模型收件簿（遮蔽侧与模型服务之间的投递/回执）
REVIEW_MODULE = "masking_review"     # 凭遮蔽复算凭单办理的人工复核记录

VOUCHER_STATUSES = ["待回执", "已完成", "留待补算", "已关闭"]
REVIEW_STATUSES = ["未领取", "已领取", "已交回", "已退回"]

MASK_TOKEN = "［MASK］"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_id(module: str) -> int:
    return max((int(row.get("id", 0)) for row in store.rows(module)), default=0) + 1


def _find(module: str, entry_id: int) -> dict[str, Any] | None:
    return next((row for row in store.rows(module) if int(row.get("id", -1)) == entry_id), None)


def _mask_score(text: str) -> int:
    """本地模型替身：同一段文本永远得到同一分值，便于并发关联核对。"""
    digest = zlib.crc32(text.encode("utf-8"))
    return 40 + digest % 60  # 落在 40-99 之间


class MaskingService:
    """遮蔽试算、模型回执关联核对、人工复核领取/交回的全部状态流转都在这里。"""

    # ---- 基础读取 ----------------------------------------------------------

    def list_cases(self) -> list[dict[str, Any]]:
        """返回带原文的案例及配套预测、实体出现位置。"""
        result = []
        for case in store.rows("case"):
            text = str(case.get("案例描述", ""))
            if "星海" not in text:
                continue
            prediction = self._find_prediction(str(case.get("登记编号", "")))
            entities = [
                row for row in store.rows("entity")
                if str(row.get("案例编号", "")) == str(case.get("登记编号", ""))
            ]
            result.append({
                "case_id": case["id"],
                "case_no": case.get("登记编号"),
                "text": text,
                "prediction": prediction,
                "entities": entities,
                "occurrences": self._occurrences(text),
            })
        return result

    def get_case_detail(self, case_id: int) -> dict[str, Any] | None:
        case = store.find("case", case_id)
        if case is None or "星海" not in str(case.get("案例描述", "")):
            return None
        text = str(case["案例描述"])
        return {
            "case_id": case["id"],
            "case_no": case.get("登记编号"),
            "text": text,
            "prediction": self._find_prediction(str(case.get("登记编号", ""))),
            "entities": [
                row for row in store.rows("entity")
                if str(row.get("案例编号", "")) == str(case.get("登记编号", ""))
            ],
            "occurrences": self._occurrences(text),
        }

    @staticmethod
    def _occurrences(text: str, term: str = "星海") -> list[dict[str, int]]:
        spans = []
        start = 0
        while True:
            idx = text.find(term, start)
            if idx < 0:
                break
            spans.append({"start": idx, "end": idx + len(term), "index": len(spans) + 1})
            start = idx + len(term)
        return spans

    def _find_prediction(self, case_no: str) -> dict[str, Any] | None:
        for row in store.rows("prediction"):
            if str(row.get("案例编号", "")) == case_no:
                return row
        return None

    def list_vouchers(self, case_id: int | None = None) -> list[dict[str, Any]]:
        rows = store.rows(VOUCHER_MODULE)
        if case_id is not None:
            rows = [row for row in rows if row.get("case_id") == case_id]
        return rows

    def get_voucher(self, voucher_id: int) -> dict[str, Any] | None:
        return _find(VOUCHER_MODULE, voucher_id)

    def list_inbox(self, request_id: str | None = None) -> list[dict[str, Any]]:
        rows = store.rows(INBOX_MODULE)
        if request_id:
            rows = [row for row in rows if row.get("request_id") == request_id]
        return rows

    def list_reviews(self, voucher_id: int | None = None) -> list[dict[str, Any]]:
        rows = store.rows(REVIEW_MODULE)
        if voucher_id is not None:
            rows = [row for row in rows if row.get("voucher_id") == voucher_id]
        return rows

    # ---- 遮蔽试算创建 ------------------------------------------------------

    def create_voucher(self, case_id: int, occurrence_index: int,
                       operator: str = "质检员") -> tuple[dict[str, Any] | None, str]:
        """选中案例里的一个出现位置，生成遮蔽复算凭单并把请求投递到模型服务。"""
        with store.edit(VOUCHER_MODULE, INBOX_MODULE, REVIEW_MODULE):
            case = store.find("case", case_id)
            if case is None:
                return None, f"案例 {case_id} 不存在或已归档"
            text = str(case.get("案例描述", ""))
            occurrences = self._occurrences(text)
            if not occurrences:
                return None, "案例原文中没有可遮蔽的实体出现位置"
            if not 1 <= occurrence_index <= len(occurrences):
                return None, f"出现位置序号须在 1-{len(occurrences)} 之间"

            target = occurrences[occurrence_index - 1]
            # 位置必须跟随本次用来评分的案例原文：凭单把原文与区间一并固化。
            masked_text = text[:target["start"]] + MASK_TOKEN + text[target["end"]:]
            prediction = self._find_prediction(str(case.get("登记编号", "")))
            if prediction is None:
                return None, f"案例 {case.get('登记编号')} 尚无预测结果，无法对照"
            original_category = str(prediction.get("预测类别", ""))
            original_score = self._as_float(prediction.get("置信度"))

            voucher_id = _next_id(VOUCHER_MODULE)
            receipt_no = f"MCV-{voucher_id:04d}"
            request_id = f"REQ-{voucher_id:04d}-1"
            voucher = {
                "id": voucher_id,
                "status": "待回执",
                "pending": True,
                "abnormal": False,
                "receipt_no": receipt_no,
                "case_id": case_id,
                "case_no": case.get("登记编号"),
                "entity_name": "星海",
                "occurrence_index": occurrence_index,
                # 锁定的遮蔽位置（随本次评分原文固化，不随后续位置更正而变）
                "mask_start": target["start"],
                "mask_end": target["end"],
                "masked_span": text[target["start"]:target["end"]],
                "case_text_snapshot": text,
                "masked_text": masked_text,
                "request_id": request_id,
                # 原预测类别与分数保留供回查，试算不回写预测表
                "original_category": original_category,
                "original_score": original_score,
                "masked_category": None,
                "masked_score": None,
                "materials_ready": False,
                "claimed_by": None,
                "review_id": None,
                "timeline": [
                    {"at": _now(), "event": "创建遮蔽复算凭单",
                     "detail": f"选中第 {occurrence_index} 处出现位置 "
                               f"[{target['start']},{target['end']})，原词「星海」保留",
                     "operator": operator},
                ],
            }
            store.rows(VOUCHER_MODULE).append(voucher)

            # 遮蔽侧把请求交给模型服务，并在收件簿留痕；首笔回执模拟「传送回执失败」。
            # 同一外层事务内直接写其他模块记录，避免嵌套连接把 SQLite 锁死。
            inbox_row = {
                "id": _next_id(INBOX_MODULE),
                "request_id": request_id,
                "receipt_no": receipt_no,
                "voucher_id": voucher_id,
                "case_no": case.get("登记编号"),
                "mask_start": target["start"],
                "mask_end": target["end"],
                "masked_span": text[target["start"]:target["end"]],
                "case_text_snapshot": text,
                "delivery_status": "已送达",
                "receipt_status": "回执传送失败",
                "attempt": 1,
                "created_at": _now(),
                "received_at": None,
            }
            store.rows(INBOX_MODULE).append(inbox_row)

            # 复核占位：未领取，材料不齐时不可采用
            review_row = {
                "id": _next_id(REVIEW_MODULE),
                "status": "未领取",
                "pending": True,
                "abnormal": False,
                "voucher_id": voucher_id,
                "receipt_no": receipt_no,
                "case_no": case.get("登记编号"),
                "reviewer": None,
                "record": None,
                "timeline": [{"at": _now(), "event": "复核占位建立", "detail": receipt_no}],
            }
            store.rows(REVIEW_MODULE).append(review_row)
            voucher["review_id"] = review_row["id"]

            return voucher, "遮蔽复算凭单已生成，模型请求已投递（首笔回执传送失败）"

    # ---- 提取人员更正当前提取位置 ------------------------------------------

    def correct_position(self, entity_id: int, new_occurrence_index: int,
                         operator: str = "提取人员") -> tuple[dict[str, Any] | None, str]:
        """更正实体提取记录的当前位置；只改提取表，绝不改写已发凭单锁定的位置。"""
        with store.edit("entity", VOUCHER_MODULE):
            entity = store.find("entity", entity_id)
            if entity is None:
                return None, f"实体提取记录 {entity_id} 不存在或已归档"
            case = next(
                (row for row in store.rows("case")
                 if str(row.get("登记编号", "")) == str(entity.get("案例编号", ""))),
                None,
            )
            if case is None:
                return None, "实体记录关联的案例不存在"
            occurrences = self._occurrences(str(case.get("案例描述", "")))
            if not 1 <= new_occurrence_index <= len(occurrences):
                return None, f"出现位置序号须在 1-{len(occurrences)} 之间"
            target = occurrences[new_occurrence_index - 1]
            old_position = entity.get("出现位置")
            entity["出现位置"] = (
                f"第{new_occurrence_index}处 [{target['start']},{target['end']})"
            )
            entity["附注"] = (
                f"{entity.get('附注', '')}｜{_now()} 位置更正：{old_position} -> "
                f"{entity['出现位置']}（操作人：{operator}）"
            ).strip("｜")

            # 已发出的凭单只追加一条轨迹，锁定位置保持不变。
            for voucher in store.rows(VOUCHER_MODULE):
                if voucher.get("case_no") == case.get("登记编号"):
                    voucher["timeline"].append({
                        "at": _now(),
                        "event": "提取位置更正（不影响凭单锁定位置）",
                        "detail": f"当前提取位置改到第 {new_occurrence_index} 处 "
                                  f"[{target['start']},{target['end']})；凭单仍锁定第 "
                                  f"{voucher['occurrence_index']} 处",
                        "operator": operator,
                    })
            return entity, "当前提取位置已更正，已发遮蔽复算凭单的锁定位置不变"

    # ---- 模型回执：关联核对后写入 ------------------------------------------

    def submit_receipt(self, voucher_id: int, request_id: str,
                       masked_span: str, mask_start: int, mask_end: int,
                       case_text: str, masked_category: str, masked_score: float,
                       operator: str = "模型服务") -> tuple[dict[str, Any] | None, str]:
        """模型晚到回执：先核对与原申请的关联，再决定写入、拒绝或留待补算。"""
        with store.edit(VOUCHER_MODULE, INBOX_MODULE):
            voucher = _find(VOUCHER_MODULE, voucher_id)
            if voucher is None:
                return None, f"遮蔽复算凭单 {voucher_id} 不存在或已归档"

            inbox = next(
                (row for row in store.rows(INBOX_MODULE)
                 if row.get("request_id") == request_id),
                None,
            )
            if inbox is None:
                return self._hold_for_rework(
                    voucher, "回执关联核对失败：模型收件簿查无该请求编号，疑似模型端并未收件",
                    operator)
            if inbox.get("delivery_status") != "已送达":
                return self._hold_for_rework(
                    voucher, f"回执关联核对失败：请求 {request_id} 未成功送达模型端", operator)

            # 并发处理核对：回执必须指向本凭单当前有效的那一次申请。
            if inbox.get("voucher_id") != voucher_id:
                return self._hold_for_rework(
                    voucher, "回执关联核对失败：回执指向的凭单与原申请不一致", operator)
            if request_id != voucher.get("request_id"):
                return self._hold_for_rework(
                    voucher,
                    f"回执关联核对失败：回执请求编号 {request_id} 与凭单当前申请 "
                    f"{voucher.get('request_id')} 不符，禁止跨申请混搭",
                    operator,
                )
            # 两份分值须对应同一段案例原文与同一个遮蔽片段。
            if case_text != voucher.get("case_text_snapshot"):
                return self._hold_for_rework(
                    voucher, "回执关联核对失败：回执案例原文与凭单固化原文不一致", operator)
            if (masked_span != voucher.get("masked_span")
                    or int(mask_start) != voucher.get("mask_start")
                    or int(mask_end) != voucher.get("mask_end")):
                return self._hold_for_rework(
                    voucher,
                    "回执关联核对失败：回执遮蔽片段/位置与凭单锁定位置不一致，"
                    "不能用新位置回执混搭",
                    operator,
                )

            # 关联全部通过，写入遮蔽侧预测（原预测类别与分数原样保留）。
            voucher["masked_category"] = str(masked_category)
            voucher["masked_score"] = float(masked_score)
            voucher["materials_ready"] = True
            voucher["status"] = "已完成"
            voucher["pending"] = False
            voucher["abnormal"] = False
            voucher["timeline"].append({
                "at": _now(),
                "event": "晚到回执关联核对通过并写入",
                "detail": f"请求 {request_id}；遮蔽类别「{masked_category}」分数 {masked_score}",
                "operator": operator,
            })
            inbox["receipt_status"] = "回执已关联"
            inbox["received_at"] = _now()
            return voucher, "回执与原申请关联一致，遮蔽预测已写入，两份输出材料齐全"

    def _hold_for_rework(self, voucher: dict[str, Any], reason: str,
                         operator: str) -> tuple[dict[str, Any], str]:
        voucher["status"] = "留待补算"
        voucher["abnormal"] = True
        voucher["timeline"].append({
            "at": _now(), "event": "回执关联核对未通过，留待补算",
            "detail": reason, "operator": operator,
        })
        return voucher, f"{reason}，该结果留待补算"

    # ---- 补算：凭单留待补算后重新向模型端投递 ------------------------------

    def request_rework(self, voucher_id: int,
                       operator: str = "质检员") -> tuple[dict[str, Any] | None, str]:
        """对留待补算的凭单重新发起一次模型申请，生成新的请求编号并留痕。"""
        with store.edit(VOUCHER_MODULE, INBOX_MODULE):
            voucher = _find(VOUCHER_MODULE, voucher_id)
            if voucher is None:
                return None, f"遮蔽复算凭单 {voucher_id} 不存在或已归档"
            if voucher.get("status") != "留待补算":
                return None, "只有「留待补算」的凭单可以发起补算"
            attempt = len([
                row for row in store.rows(INBOX_MODULE)
                if row.get("voucher_id") == voucher_id
            ]) + 1
            request_id = f"REQ-{voucher_id:04d}-{attempt}"
            voucher["request_id"] = request_id
            voucher["status"] = "待回执"
            voucher["pending"] = True
            voucher["abnormal"] = False
            voucher["timeline"].append({
                "at": _now(), "event": "发起补算申请",
                "detail": f"新请求编号 {request_id}，沿用凭单锁定的同一遮蔽片段",
                "operator": operator,
            })
            inbox_row = {
                "id": _next_id(INBOX_MODULE),
                "request_id": request_id,
                "receipt_no": voucher["receipt_no"],
                "voucher_id": voucher_id,
                "case_no": voucher["case_no"],
                "mask_start": voucher["mask_start"],
                "mask_end": voucher["mask_end"],
                "masked_span": voucher["masked_span"],
                "case_text_snapshot": voucher["case_text_snapshot"],
                "delivery_status": "已送达",
                "receipt_status": "待回执",
                "attempt": attempt,
                "created_at": _now(),
                "received_at": None,
            }
            store.rows(INBOX_MODULE).append(inbox_row)
            return voucher, f"补算申请已投递，请求编号 {request_id}"

    # ---- 人工复核：领取、交回、退回 ----------------------------------------

    def claim_review(self, voucher_id: int, reviewer: str,
                     operator: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """人工复核领取遮蔽试算凭证；材料不齐或已被领走时拒绝。"""
        with store.edit(VOUCHER_MODULE, REVIEW_MODULE):
            voucher = _find(VOUCHER_MODULE, voucher_id)
            if voucher is None:
                return None, f"遮蔽复算凭单 {voucher_id} 不存在或已归档"
            review = next(
                (row for row in store.rows(REVIEW_MODULE) if row.get("voucher_id") == voucher_id),
                None,
            )
            if review is None:
                return None, "凭单缺少复核占位记录，不能领取"
            if review.get("status") in ("已领取", "已交回"):
                return None, "该遮蔽试算凭证已被人工复核领走，不能重复领取"
            if voucher.get("status") == "留待补算":
                return None, "凭单处于留待补算状态，补齐依据前不能领取"
            # 领取允许发生在回执晚到期间；是否可供归因复核采用在交回时才强制核对。
            review["status"] = "已领取"
            review["reviewer"] = reviewer
            review["materials_ready_at_claim"] = bool(voucher.get("materials_ready"))
            review["timeline"].append({
                "at": _now(), "event": "人工复核领取凭证",
                "detail": f"领取人 {reviewer}；领取时材料"
                          f"{'已齐全' if voucher.get('materials_ready') else '未齐全（暂不可采用）'}",
                "operator": operator or reviewer,
            })
            voucher["claimed_by"] = reviewer
            voucher["timeline"].append({
                "at": _now(), "event": "凭证被人工复核领取", "detail": f"领取人 {reviewer}",
                "operator": operator or reviewer,
            })
            return review, f"复核员 {reviewer} 已领取凭单 {voucher['receipt_no']}"

    def submit_review(self, voucher_id: int, record: str,
                      operator: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """凭已经领取的遮蔽复算凭单交回办理记录。"""
        with store.edit(VOUCHER_MODULE, REVIEW_MODULE):
            voucher = _find(VOUCHER_MODULE, voucher_id)
            if voucher is None:
                return None, f"遮蔽复算凭单 {voucher_id} 不存在或已归档"
            review = next(
                (row for row in store.rows(REVIEW_MODULE) if row.get("voucher_id") == voucher_id),
                None,
            )
            if review is None or review.get("status") != "已领取":
                return None, "复核尚未领取该凭单，不能交回办理记录（禁止使用无证凭单）"
            if not voucher.get("materials_ready"):
                return None, "两份输出材料未齐全，办理记录不能交回"
            if voucher.get("status") == "留待补算":
                return None, "凭单留待补算中，补齐依据前不能交回"
            review["status"] = "已交回"
            review["record"] = record
            review["pending"] = False
            review["timeline"].append({
                "at": _now(), "event": "交回办理记录",
                "detail": record, "operator": operator or review.get("reviewer"),
            })
            voucher["timeline"].append({
                "at": _now(), "event": "人工复核交回办理记录（未换凭单）",
                "detail": f"沿用领取时锁定的第 {voucher['occurrence_index']} 处位置，"
                          "未改绑使用当前提取位置的凭单",
                "operator": operator or review.get("reviewer"),
            })
            return review, "办理记录已凭领取的遮蔽复算凭单交回"

    def withdraw_review(self, voucher_id: int,
                        operator: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """复核退回：解除领取绑定；不允许直接改绑另一张凭单。"""
        with store.edit(VOUCHER_MODULE, REVIEW_MODULE):
            voucher = _find(VOUCHER_MODULE, voucher_id)
            if voucher is None:
                return None, f"遮蔽复算凭单 {voucher_id} 不存在或已归档"
            review = next(
                (row for row in store.rows(REVIEW_MODULE) if row.get("voucher_id") == voucher_id),
                None,
            )
            if review is None or review.get("status") != "已领取":
                return None, "只有已领取状态的复核可以退回"
            # 即便凭单随后进入留待补算，领取绑定仍应能解除；解除后须重新领取，不会自动改绑。
            review["status"] = "已退回"
            review["pending"] = True
            review["timeline"].append({
                "at": _now(), "event": "复核退回，解除凭单领取绑定",
                "detail": "如需继续办理须重新领取，系统不会自动改绑其他凭单",
                "operator": operator or review.get("reviewer"),
            })
            voucher["claimed_by"] = None
            voucher["timeline"].append({
                "at": _now(), "event": "领取绑定解除", "detail": "未改绑当前提取位置凭单",
                "operator": operator or review.get("reviewer"),
            })
            return review, "复核已退回，凭单领取绑定已解除"

    # ---- 试算不回写原预测：供查询核对 --------------------------------------

    def original_prediction_unchanged(self, case_no: str) -> dict[str, Any] | None:
        """第一次评分返回后查询原预测，确认类别和分数未因试算改变。"""
        prediction = self._find_prediction(case_no)
        if prediction is None:
            return None
        return {
            "案例编号": prediction.get("案例编号"),
            "预测类别": prediction.get("预测类别"),
            "置信度": prediction.get("置信度"),
            "模型版本": prediction.get("模型版本"),
            "status": prediction.get("status"),
        }

    @staticmethod
    def _as_float(value: Any) -> float:
        try:
            return round(float(value), 4)
        except (TypeError, ValueError):
            return 0.0


masking_service = MaskingService()
