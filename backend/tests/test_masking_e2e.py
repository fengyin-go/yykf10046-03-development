"""遮蔽试算端到端场景测试（服务层状态机全流程，无需 httpx）。

覆盖需求：
1. 两处星海只选第二处：凭单锁定第二处区间，原文与原词保留；
2. 模型端收到遮蔽侧后断线（首笔回执传送失败），提取人员把当前位置改到第一处，
   凭单锁定位置不变；
3. 第二次推理晚到回执：位置与原申请一致才写入，原预测类别/分数不被试算改写；
4. 晚到回执若携带更正后的新位置 → 关联核对失败 → 留待补算，禁止混搭；
5. 人工复核先领走旧凭证，材料未齐不能交回；晚到正确回执到账后才能交回；
6. 不能悄悄换成使用当前提取位置的凭单；重复领取被拒；
7. 另造一笔模型端并未收件的待办：无证凭单不能采用，补齐依据（补算）后才能办；
8. 并发关联核对：回执请求编号/凭单/原文/遮蔽片段任一不符即拒绝。
"""
from __future__ import annotations

import os
import sys
import tempfile

# 使用独立临时库，避免污染开发库
_tmp = tempfile.mkdtemp(prefix="masking-e2e-")
os.environ["WORKBENCH_DB"] = os.path.join(_tmp, "e2e.sqlite3")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.masking import MASK_TOKEN, masking_service as m  # noqa: E402
from app.store import store  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


def section(title: str) -> None:
    print(f"\n=== {title} ===")


# ---------------------------------------------------------------------------
section("场景0：案例原文两处星海，初始提取位置核对")
case = m.get_case_detail(4)
check("案例 CASE-XH-01 有两处星海", len(case["occurrences"]) == 2, str(case["occurrences"]))
second = case["occurrences"][1]
check("第二处区间为 [25,27)", (second["start"], second["end"]) == (25, 27), str(second))
check("第二处原文仍是「星海」", case["text"][second["start"]:second["end"]] == "星海")
entities = {e["id"]: e for e in case["entities"]}
check("实体记录5初始指向第二处", "[25,27)" in entities[5]["出现位置"], entities[5]["出现位置"])
original_pred = m.original_prediction_unchanged("CASE-XH-01")
check("原预测类别为数据同步异常", original_pred["预测类别"] == "数据同步异常")
check("原预测分数为 0.87", float(original_pred["置信度"]) == 0.87)

# ---------------------------------------------------------------------------
section("场景1：质检员只选第二处，创建遮蔽复算凭单（首次推理已回，回执传送失败）")
voucher, msg = m.create_voucher(case_id=4, occurrence_index=2)
check("凭单创建成功", voucher is not None, msg)
vid = voucher["id"]
check("凭单初始状态待回执", voucher["status"] == "待回执")
check("凭单锁定第二处区间", (voucher["mask_start"], voucher["mask_end"]) == (25, 27))
check("锁定遮蔽片段原词保留为星海", voucher["masked_span"] == "星海")
check("遮蔽文本在第二处替换、第一处保留",
      voucher["masked_text"].count(MASK_TOKEN) == 1
      and voucher["masked_text"][5:7] == "星海"
      and MASK_TOKEN in voucher["masked_text"][20:35])
check("凭单固化案例原文快照", voucher["case_text_snapshot"] == case["text"])
check("原预测类别保留在凭单", voucher["original_category"] == "数据同步异常")
check("原预测分数保留在凭单", float(voucher["original_score"]) == 0.87)
check("遮蔽预测尚为空", voucher["masked_category"] is None and voucher["masked_score"] is None)
check("两份材料未齐全", voucher["materials_ready"] is False)
inbox_rows = [r for r in m.list_inbox() if r["voucher_id"] == vid]
check("模型收件簿有一条投递", len(inbox_rows) == 1)
check("模型端已收件", inbox_rows[0]["delivery_status"] == "已送达")
check("首笔回执传送失败", inbox_rows[0]["receipt_status"] == "回执传送失败")
check("请求编号为 REQ-xxxx-1", voucher["request_id"] == f"REQ-{vid:04d}-1")

# ---------------------------------------------------------------------------
section("场景2：恢复传送前，提取人员把原提取位置更正到开头那个星海")
entity5, cmsg = m.correct_position(entity_id=5, new_occurrence_index=1)
check("位置更正成功", entity5 is not None, cmsg)
check("实体记录5当前位置改到第一处", "[5,7)" in entity5["出现位置"], entity5["出现位置"])
voucher_now = m.get_voucher(vid)
check("凭单锁定位置仍是第二处[25,27)",
      (voucher_now["mask_start"], voucher_now["mask_end"]) == (25, 27))
check("凭单轨迹记录了位置更正且不影响锁定位置",
      any("不影响凭单锁定位置" in e["event"] for e in voucher_now["timeline"]))
check("遮蔽片段原词仍保留", voucher_now["masked_span"] == "星海")

# ---------------------------------------------------------------------------
section("场景3：人工复核在回执晚到前先领走旧试算凭证")
review, rmsg = m.claim_review(vid, reviewer="复核员乙")
check("领取成功（允许回执晚到期间先领取）", review is not None, rmsg)
check("领取时材料未齐全已留痕", review.get("materials_ready_at_claim") is False)
review2, rmsg2 = m.claim_review(vid, reviewer="复核员丙")
check("重复领取被拒", review2 is None and "已被人工复核领走" in rmsg2, rmsg2)
review_submit, smsg = m.submit_review(vid, record="尝试在材料未齐时交回")
check("材料未齐不能交回办理记录", review_submit is None and "材料" in smsg, smsg)

# ---------------------------------------------------------------------------
section("场景4a：晚到回执若用更正后的新位置（第一处）→ 关联核对失败，留待补算")
bad_receipt, bmsg = m.submit_receipt(
    voucher_id=vid, request_id=voucher_now["request_id"],
    masked_span="星海", mask_start=5, mask_end=7,
    case_text=case["text"], masked_category="登录鉴权异常", masked_score=0.61)
check("新位置回执被拒绝", bad_receipt["status"] == "留待补算", bmsg)
check("拒绝原因明确禁止新位置混搭", "不能用新位置回执混搭" in bmsg)
check("凭单标记异常", bad_receipt["abnormal"] is True)
check("遮蔽预测仍未写入", bad_receipt["masked_category"] is None)
# 留待补算期间，已领取的复核交回仍被拒（材料未齐或留待补算任一不满足都拒绝）
held, hmsg = m.submit_review(vid, record="留待补算期间强行交回")
check("留待补算期间交回被拒", held is None and ("补算" in hmsg or "材料" in hmsg), hmsg)

section("场景4b：补算后交回真正采用第二处的晚回执 → 关联通过，写入分值")
rework, wmsg = m.request_rework(vid)
check("补算申请发起成功", rework is not None and rework["status"] == "待回执", wmsg)
check("补算生成新请求编号 REQ-xxxx-2", rework["request_id"] == f"REQ-{vid:04d}-2")
check("补算沿用同一锁定遮蔽片段", (rework["mask_start"], rework["mask_end"]) == (25, 27))
inbox2 = [r for r in m.list_inbox() if r["voucher_id"] == vid]
check("收件簿新增补算投递", len(inbox2) == 2 and inbox2[-1]["request_id"].endswith("-2"))

good_receipt, gmsg = m.submit_receipt(
    voucher_id=vid, request_id=rework["request_id"],
    masked_span="星海", mask_start=25, mask_end=27,
    case_text=case["text"], masked_category="数据同步异常", masked_score=0.74)
check("第二处晚回执关联通过并写入", good_receipt is not None
      and good_receipt["status"] == "已完成", gmsg)
check("遮蔽类别已写入", good_receipt["masked_category"] == "数据同步异常")
check("遮蔽分数已写入", float(good_receipt["masked_score"]) == 0.74)
check("两份材料齐全", good_receipt["materials_ready"] is True)
check("原预测类别与分数仍保留", good_receipt["original_category"] == "数据同步异常"
      and float(good_receipt["original_score"]) == 0.87)
last_inbox = [r for r in m.list_inbox() if r["voucher_id"] == vid][-1]
check("收件簿回执状态更新为已关联", last_inbox["receipt_status"] == "回执已关联"
      and last_inbox["received_at"] is not None)

# 交回已经领取的复核（一直绑定旧凭单，未换单）
review_done, dmsg = m.submit_review(vid, record="确认遮蔽第二处星海后分值由0.87降至0.74")
check("凭已领取凭单成功交回办理记录", review_done is not None
      and review_done["status"] == "已交回", dmsg)
voucher_final = m.get_voucher(vid)
check("交回轨迹声明沿用锁定位置未换凭单",
      any("未换凭单" in e["event"] or "未改绑" in e.get("detail", "")
          for e in voucher_final["timeline"]))

# ---------------------------------------------------------------------------
section("场景5：原预测未因试算改变（第一次评分结果查询）")
pred_after = m.original_prediction_unchanged("CASE-XH-01")
check("原预测类别未变", pred_after["预测类别"] == "数据同步异常")
check("原预测分数未变", float(pred_after["置信度"]) == 0.87)
pred_row = store.find("prediction", 4)
check("预测表记录本身未被回写", pred_row["预测类别"] == "数据同步异常"
      and float(pred_row["置信度"]) == 0.87)

# ---------------------------------------------------------------------------
section("场景6：并发关联核对——请求编号/凭单/原文/片段不符均拒绝")
v2, _ = m.create_voucher(case_id=4, occurrence_index=2)
# 6a 收件簿不存在的请求编号（模型端并未收件）
r1, m1 = m.submit_receipt(
    voucher_id=v2["id"], request_id="REQ-GHOST-9",
    masked_span="星海", mask_start=25, mask_end=27, case_text=case["text"],
    masked_category="x", masked_score=0.5)
check("收件簿查无请求编号 → 留待补算", r1["status"] == "留待补算" and "查无该请求编号" in m1)
# 6b 凭单与请求指向不一致：用凭单1的补算请求号冒充凭单2的回执
r2, m2 = m.submit_receipt(
    voucher_id=v2["id"], request_id=f"REQ-{vid:04d}-2",
    masked_span="星海", mask_start=25, mask_end=27, case_text=case["text"],
    masked_category="x", masked_score=0.5)
check("回执指向别的凭单 → 留待补算", r2["status"] == "留待补算" and "不一致" in m2, m2)
# 6c 原文被篡改
r3, m3 = m.submit_receipt(
    voucher_id=v2["id"], request_id=v2["request_id"],
    masked_span="星海", mask_start=25, mask_end=27,
    case_text=case["text"] + "被改过",
    masked_category="x", masked_score=0.5)
check("案例原文不符 → 留待补算", r3["status"] == "留待补算" and "原文不一致" in m3)
# 6d 遮蔽片段不一致
r4, m4 = m.submit_receipt(
    voucher_id=v2["id"], request_id=v2["request_id"],
    masked_span="星", mask_start=25, mask_end=26, case_text=case["text"],
    masked_category="x", masked_score=0.5)
check("遮蔽片段不符 → 留待补算", r4["status"] == "留待补算" and "遮蔽片段" in m4)

# ---------------------------------------------------------------------------
section("场景7：另造一笔模型端并未收件的待办——无证凭单不可采用，补齐后才能办")
v3, _ = m.create_voucher(case_id=5, occurrence_index=2)
ghost_request = f"GHOST-{v3['id']:04d}-X"
# 通过路由层函数登记未收件待办（不产生模型收件簿条目）
from app.routers.masking import register_undelivered_pending, InboxCreatePayload  # noqa: E402
pending = register_undelivered_pending(InboxCreatePayload(
    voucher_id=v3["id"], request_id=ghost_request, note="模型端未收到该申请"))
check("未收件待办已登记且无收件簿记录",
      pending.ok and pending.data["inbox_record"] is None)
check("幽灵请求在收件簿中查无记录", len(m.list_inbox(request_id=ghost_request)) == 0)
# 材料未齐时复核可以先领取凭证
claimed7, cmsg7 = m.claim_review(v3["id"], reviewer="复核员丁")
check("回执晚到期间允许先领取凭证", claimed7 is not None and claimed7["status"] == "已领取", cmsg7)
no_evidence, nmsg = m.submit_review(v3["id"], record="材料未齐试图交回")
check("两份材料未齐，无证凭单不能交回采用", no_evidence is None and "材料" in nmsg, nmsg)
# 携带幽灵请求编号的回执无法通过关联核对
ghost_receipt, gmsg7 = m.submit_receipt(
    voucher_id=v3["id"], request_id=ghost_request,
    masked_span="星海", mask_start=25, mask_end=27,
    case_text=m.get_case_detail(5)["text"],
    masked_category="网关超时", masked_score=0.66)
check("无证回执关联核对失败 → 留待补算",
      ghost_receipt["status"] == "留待补算" and "查无该请求编号" in gmsg7, gmsg7)
# 留待补算期间，已领取的复核交回仍被拒
held, hmsg = m.submit_review(v3["id"], record="留待补算期间再次试图交回")
check("留待补算期间交回被拒", held is None and ("补算" in hmsg or "材料" in hmsg), hmsg)
# 走补算流程补齐依据
rw3, _ = m.request_rework(v3["id"])
ok3, okmsg = m.submit_receipt(
    voucher_id=v3["id"], request_id=rw3["request_id"],
    masked_span="星海", mask_start=25, mask_end=27,
    case_text=m.get_case_detail(5)["text"],
    masked_category="网关超时", masked_score=0.69)
check("补算回执关联通过", ok3["status"] == "已完成", okmsg)
done3, d3msg = m.submit_review(v3["id"], record="补齐依据后交回")
check("补齐依据后才能交回办理", done3 is not None and done3["status"] == "已交回", d3msg)

# ---------------------------------------------------------------------------
section("场景8：退回后不得自动改绑当前提取位置的凭单")
v4, _ = m.create_voucher(case_id=4, occurrence_index=1)
m.claim_review(v4["id"], reviewer="复核员戊")
wd, wdmsg = m.withdraw_review(v4["id"])
check("退回成功", wd is not None and wd["status"] == "已退回", wdmsg)
v4_now = m.get_voucher(v4["id"])
check("退回轨迹声明未改绑当前提取位置凭单",
      any("未改绑" in e["detail"] for e in v4_now["timeline"]))
check("凭单 claimed_by 已清空", v4_now["claimed_by"] is None)
# 退回后不能直接交回，必须重新领取
again, amsg = m.submit_review(v4["id"], record="未重新领取直接交回")
check("退回后未重新领取不能交回", again is None and "尚未领取" in amsg, amsg)

# ---------------------------------------------------------------------------
section("汇总")
print(f"通过 {PASS} 项，失败 {FAIL} 项")
sys.exit(1 if FAIL else 0)
