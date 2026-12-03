"""遮蔽试算 HTTP 集成测试：通过真实 uvicorn 服务验证路由、关联核对与错误码。

用法：WORKBENCH_DB 指向独立库后启动服务，再运行本脚本（默认 127.0.0.1:8011）。
"""
from __future__ import annotations

import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8011/api"
PASS = 0
FAIL = 0


def call(method: str, path: str, payload: dict | None = None, expect_ok: bool = True):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def check(name: str, condition: bool, detail="") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


print("=== HTTP-1 案例列表含两处星海及出现区间 ===")
_, body = call("GET", "/masking/cases")
xh01 = next(c for c in body["items"] if c["case_no"] == "CASE-XH-01")
check("两处出现位置", [o["index"] for o in xh01["occurrences"]] == [1, 2])
check("第二处 [25,27)", xh01["occurrences"][1]["start"] == 25
      and xh01["occurrences"][1]["end"] == 27)
check("原预测类别/分数随案例返回",
      xh01["prediction"]["预测类别"] == "数据同步异常"
      and float(xh01["prediction"]["置信度"]) == 0.87)

print("=== HTTP-2 创建凭单只选第二处 ===")
_, body = call("POST", "/masking/vouchers", {"case_id": 4, "occurrence_index": 2})
check("创建成功", body["ok"], body.get("message"))
v = body["entry"]
vid = v["id"]
check("锁定第二处", (v["mask_start"], v["mask_end"]) == (25, 27))
check("原词保留", v["masked_span"] == "星海")
check("状态待回执、材料未齐", v["status"] == "待回执" and v["materials_ready"] is False)
_, inbox = call("GET", "/masking/inbox")
mine = [r for r in inbox["items"] if r["voucher_id"] == vid]
check("首笔回执传送失败", mine[0]["receipt_status"] == "回执传送失败")

print("=== HTTP-3 位置更正到第一处，凭单锁定不变 ===")
_, body = call("POST", "/masking/correct-position",
               {"entity_id": 5, "new_occurrence_index": 1})
check("更正成功", body["ok"], body.get("message"))
check("实体记录改到第一处", "[5,7)" in body["entry"]["出现位置"])
_, detail = call("GET", f"/masking/vouchers/{vid}")
check("凭单仍锁定第二处",
      (detail["voucher"]["mask_start"], detail["voucher"]["mask_end"]) == (25, 27))

print("=== HTTP-4 复核先领取；材料未齐交回被拒 ===")
_, body = call("POST", "/masking/reviews/claim", {"voucher_id": vid, "reviewer": "复核员乙"})
check("领取成功", body["ok"], body.get("message"))
_, body = call("POST", "/masking/reviews/claim", {"voucher_id": vid, "reviewer": "复核员丙"})
check("重复领取被拒", not body["ok"] and "已被人工复核领走" in body["message"])
_, body = call("POST", "/masking/reviews/submit", {"voucher_id": vid, "record": "提前交回"})
check("材料未齐交回被拒", not body["ok"] and "材料" in body["message"], body.get("message"))

print("=== HTTP-5 新位置晚回执 → 关联失败留待补算 ===")
_, body = call("POST", "/masking/receipts", {
    "voucher_id": vid, "request_id": detail["voucher"]["request_id"],
    "masked_span": "星海", "mask_start": 5, "mask_end": 7,
    "case_text": xh01["text"], "masked_category": "登录鉴权异常", "masked_score": 0.61})
check("新位置回执被拒并留待补算",
      not body["ok"] and body["entry"]["status"] == "留待补算"
      and "混搭" in body["message"], body.get("message"))

print("=== HTTP-6 补算后第二处晚回执通过，原预测未变 ===")
_, body = call("POST", "/masking/rework", {"voucher_id": vid})
check("补算发起成功", body["ok"], body.get("message"))
new_req = body["entry"]["request_id"]
_, body = call("POST", "/masking/receipts", {
    "voucher_id": vid, "request_id": new_req,
    "masked_span": "星海", "mask_start": 25, "mask_end": 27,
    "case_text": xh01["text"], "masked_category": "数据同步异常", "masked_score": 0.74})
check("正确回执写入", body["ok"] and body["entry"]["status"] == "已完成", body.get("message"))
check("遮蔽分值 0.74", float(body["entry"]["masked_score"]) == 0.74)
_, pred = call("GET", "/masking/predictions/CASE-XH-01")
check("原预测类别分数未因试算改变",
      pred["预测类别"] == "数据同步异常" and float(pred["置信度"]) == 0.87)

print("=== HTTP-7 凭领取凭单交回办理记录 ===")
_, body = call("POST", "/masking/reviews/submit",
               {"voucher_id": vid, "record": "确认第二处遮蔽后 0.87→0.74"})
check("交回成功", body["ok"] and body["entry"]["status"] == "已交回", body.get("message"))
_, detail2 = call("GET", f"/masking/vouchers/{vid}")
check("对照视图含试算前后分值与选中位置",
      detail2["voucher"]["original_score"] == 0.87
      and detail2["voucher"]["masked_score"] == 0.74
      and detail2["voucher"]["occurrence_index"] == 2)

print("=== HTTP-8 模型端未收件待办：无证回执拒绝，补齐后可办 ===")
_, body = call("POST", "/masking/vouchers", {"case_id": 5, "occurrence_index": 2})
v3 = body["entry"]
_, body = call("POST", "/masking/inbox/pending",
               {"voucher_id": v3["id"], "request_id": "GHOST-0009", "note": "模型端未收到"})
check("未收件待办已登记", body["ok"] and body["data"]["inbox_record"] is None)
_, body = call("POST", "/masking/receipts", {
    "voucher_id": v3["id"], "request_id": "GHOST-0009",
    "masked_span": "星海", "mask_start": 25, "mask_end": 27,
    "case_text": next(c for c in call("GET", "/masking/cases")[1]["items"]
                      if c["case_no"] == "CASE-XH-02")["text"],
    "masked_category": "网关超时", "masked_score": 0.66})
check("无证回执留待补算",
      not body["ok"] and body["entry"]["status"] == "留待补算", body.get("message"))
_, body = call("POST", "/masking/rework", {"voucher_id": v3["id"]})
req3 = body["entry"]["request_id"]
_, body = call("POST", "/masking/receipts", {
    "voucher_id": v3["id"], "request_id": req3,
    "masked_span": "星海", "mask_start": 25, "mask_end": 27,
    "case_text": next(c for c in call("GET", "/masking/cases")[1]["items"]
                      if c["case_no"] == "CASE-XH-02")["text"],
    "masked_category": "网关超时", "masked_score": 0.69})
check("补算回执通过", body["ok"], body.get("message"))
_, body = call("POST", "/masking/reviews/claim", {"voucher_id": v3["id"], "reviewer": "复核员丁"})
check("补算后领取成功", body["ok"], body.get("message"))
_, body = call("POST", "/masking/reviews/submit", {"voucher_id": v3["id"], "record": "补齐后交回"})
check("补齐依据后交回成功", body["ok"], body.get("message"))

print(f"\nHTTP 集成测试：通过 {PASS} 项，失败 {FAIL} 项")
sys.exit(1 if FAIL else 0)
