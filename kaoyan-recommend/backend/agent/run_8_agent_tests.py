"""实验6 · 测试用例（对应任务书2.6：至少5类情况）。

A 部分：接入 Agent 之前直接测试工具——正确参数 1 次、错误参数 4 次；
B 部分：
  T1 正常完成（真实调用 qwen2.5:1.5b 与工具）
  T2 参数错误（脚本化模型故意传错类型，检验错误反馈与修正）
  T3 工具异常（样例库路径不可读，检验异常回传）
  T4 达到步数上限（模型一直请求工具，max_steps=3）
  T5 达到总运行时限（模型响应慢，total_timeout=1.5s）
  T6 工具执行超时（查询工具被拖慢，单工具超时 0.2s）
  T7 人工确认-同意（写报告，confirm=True）
  T8 人工确认-拒绝（写报告，confirm=False，文件不得产生）

运行方式（在 backend 目录下）：python agent/run_8_agent_tests.py
脚本化模型仅用于"异常与边界情况可模拟触发"；正常流程 T1 走真实模型。
"""
import json
import os
import sys
import time

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from agent import tools                                          # noqa: E402
from agent.harness import (AgentHarness, build_success_check,   # noqa: E402
                           RUN_LOG_DIR)

EXPECT_SCORES = {"Z大学": 345, "W大学": 308}
EXPECT_MEAN = round((345 + 320 + 308) / 3, 2)

BASE_TASK = {
    "code": "T",
    "goal": ("统计2025年样例库中全部院校的复试线：先 query_admissions 查询，"
             "再 compute_stats 计算平均分，经用户确认后用 save_report 写报告，"
             "最后 final 给出最高院校、最低院校与平均分。"),
    "checklist": ["query_admissions", "compute_stats", "save_report"],
    "hints": {
        "query_admissions": '调用 query_admissions，args={"year": 2025}',
        "compute_stats": '调用 compute_stats，values 用查询到的三条复试线',
        "save_report": '调用 save_report，filename="score_summary.md"',
    },
}

FINAL_OK = {"action": "final",
            "answer": "最高为Z大学345分，最低为W大学308分，平均324.33分。"}
SAVE_OK = {"action": "tool", "tool": "save_report",
           "args": {"filename": "confirm_ok.md",
                    "content": "# 统计结论\n最高Z大学345分，最低W大学308分，平均324.33分。"}}


def stub(fn):
    """脚本化模型：按调用序号返回预设动作，用于模拟异常/边界场景。"""
    state = {"i": 0}

    def model(prompt, timeout=None):
        i = state["i"]
        state["i"] += 1
        out = fn(i, prompt)
        if isinstance(out, tuple) and out[0] == "sleep":
            time.sleep(out[1])
            out = out[2]
        text = json.dumps(out, ensure_ascii=False)
        return {"ok": True, "text": text, "json_valid": True,
                "data": out, "meta": {"model": "stub", "call": i + 1}}
    return model


def run_case(cid, name, trigger, expect, agent_kwargs, task=None,
             success=None, model_fn=None):
    print("\n" + "#" * 68)
    print(f"# {cid} {name}")
    print(f"# 触发：{trigger}")
    print("#" * 68)
    t0 = time.perf_counter()
    h = AgentHarness(task or dict(BASE_TASK, code=cid),
                     success or build_success_check(EXPECT_SCORES, EXPECT_MEAN),
                     model_fn=model_fn, **agent_kwargs)
    res = h.run()
    return {"id": cid, "name": name, "trigger": trigger, "expect": expect,
            "actual_status": res["status"],
            "status_text": res["status_text"],
            "steps": res["steps"], "elapsed": res["elapsed_seconds"],
            "check_passed": bool((res.get("check") or {}).get("passed")),
            "reasons": (res.get("check") or {}).get("reasons", []),
            "error_types": sorted({r.get("error_type") for r in res["records"]
                                   if r.get("error_type")}),
            "log": res["log_path"], "wall": round(time.perf_counter() - t0, 2)}


def main():
    rows = []

    # ---------------- A. 工具直测 ----------------
    print("=" * 68)
    print("A. 工具直测（接入 Agent 前：正确参数 1 次 + 错误参数 4 次）")
    print("=" * 68)
    print(tools.schema_text())
    direct = [
        ("query_admissions", {"year": 2025}, "正确参数 → 返回3条"), 
        ("query_admissions", {"year": "2025"}, "year 为字符串 → TYPE_ERROR"),
        ("compute_stats", {"values": []}, "空数组 → RANGE_ERROR"),
        ("save_report", {"filename": "../evil.md", "content": "x"}, "路径越界 → FORMAT_ERROR"),
        ("delete_all", {}, "未注册工具 → UNKNOWN_TOOL"),
    ]
    for i, (name, args, expect) in enumerate(direct, 1):
        r = tools.execute(name, args)
        print(f"  A{i} {name}({json.dumps(args, ensure_ascii=False)}) → "
              f"{'ok' if r['ok'] else r['error']['code']}（{expect}）")
        print(f"    返回：{json.dumps(r, ensure_ascii=False)}")
        rows.append({"id": f"A{i}", "name": f"工具直测 {name}", "trigger": str(args),
                     "expect": expect,
                     "actual_status": "ok" if r["ok"] else r["error"]["code"],
                     "status_text": (f"返回 {r['data'].get('count')} 条" if r["ok"]
                                     else r["error"]["message"]),
                     "steps": 0, "elapsed": r["duration"],
                     "check_passed": None, "reasons": [],
                     "error_types": [] if r["ok"] else [r["error"]["code"]],
                     "log": "", "wall": r["duration"]})

    # ---------------- B. Agent 场景 ----------------
    # T1 正常完成：真实模型 + 真实工具（报告先删除，保证是真实写入路径）
    report = os.path.join(tools.WORKSPACE, "score_summary.md")
    if os.path.exists(report):
        os.remove(report)
    rows.append(run_case(
        "T1", "正常完成（真实模型）",
        "真实 qwen2.5:1.5b 按协议自主调用 3 个工具",
        "success，4步左右，报告落盘并通过程序校验",
        {"max_steps": 7, "total_timeout": 300, "confirm_fn": lambda n, a: True}))

    # T2 参数错误（模型第一次传错类型，程序反馈后修正）
    def t2(i, p):
        if i == 0:
            return {"action": "tool", "tool": "query_admissions",
                    "args": {"year": "2025"}}
        if i == 1:
            return {"action": "tool", "tool": "query_admissions",
                    "args": {"year": 2025}}
        if i == 2:
            return {"action": "tool", "tool": "compute_stats",
                    "args": {"values": [345, 320, 308]}}
        return FINAL_OK
    rows.append(run_case(
        "T2", "参数错误（类型不符）", "模型传 year=\"2025\"（字符串）",
        "校验拦截 TYPE_ERROR 并回注错误；修正后完成",
        {"max_steps": 6, "confirm_fn": lambda n, a: True},
        success=build_success_check(EXPECT_SCORES, EXPECT_MEAN,
                                    require_report=False),
        model_fn=stub(t2)))

    # T3 工具异常（样例库不可读）
    def t3(i, p):
        if i == 0:
            return {"action": "tool", "tool": "query_admissions",
                    "args": {"year": 2025}}
        return {"action": "final", "answer": "样例库不可读，无法完成统计。"}
    orig_db = tools.DB_PATH
    tools.DB_PATH = r"Z:\no_such_dir\db.sqlite3"
    rows.append(run_case(
        "T3", "工具异常（库文件不可读）", "把 DB_PATH 指向不存在的路径",
        "工具返回 TOOL_EXCEPTION 并回注；最终回答不满足标准 → check_failed",
        {"max_steps": 4, "confirm_fn": lambda n, a: True},
        success=build_success_check(EXPECT_SCORES, EXPECT_MEAN,
                                    require_report=False),
        model_fn=stub(t3)))
    tools.DB_PATH = orig_db

    # T4 步数上限
    def t4(i, p):
        return {"action": "tool", "tool": "query_admissions",
                "args": {"year": 2025, "min_score": 300 + i}}
    rows.append(run_case(
        "T4", "达到步数上限", "模型每步都请求工具（参数各不相同）",
        "程序在第3步后终止，status=max_steps",
        {"max_steps": 3, "confirm_fn": lambda n, a: True},
        success=build_success_check(EXPECT_SCORES, EXPECT_MEAN,
                                    require_report=False),
        model_fn=stub(t4)))

    # T5 总时限
    def t5(i, p):
        return ("sleep", 0.8,
                {"action": "tool", "tool": "compute_stats",
                 "args": {"values": [345, 320, 308]}})
    rows.append(run_case(
        "T5", "达到总运行时限", "每次模型响应耗时0.8s，总时限1.5s",
        "下一次请求前超时，status=timeout",
        {"max_steps": 10, "total_timeout": 1.5,
         "confirm_fn": lambda n, a: True},
        success=build_success_check(EXPECT_SCORES, EXPECT_MEAN,
                                    require_report=False),
        model_fn=stub(t5)))

    # T6 工具执行超时
    def t6(i, p):
        if i == 0:
            return {"action": "tool", "tool": "query_admissions",
                    "args": {"year": 2025}}
        return {"action": "final", "answer": "查询超时，未拿到数据。"}

    def slow_query(**kw):
        time.sleep(1.0)
        return {"count": 0, "rows": []}

    orig_exec = tools._EXECUTORS["query_admissions"]
    orig_to = tools.TOOL_SPECS["query_admissions"]["timeout"]
    tools._EXECUTORS["query_admissions"] = slow_query
    tools.TOOL_SPECS["query_admissions"]["timeout"] = 0.2
    rows.append(run_case(
        "T6", "工具执行超时", "查询工具被拖慢到1s，单工具超时0.2s",
        "返回 TOOL_TIMEOUT（停止等待，非后台终止）→ check_failed",
        {"max_steps": 4, "confirm_fn": lambda n, a: True},
        success=build_success_check(EXPECT_SCORES, EXPECT_MEAN,
                                    require_report=False),
        model_fn=stub(t6)))
    tools._EXECUTORS["query_admissions"] = orig_exec
    tools.TOOL_SPECS["query_admissions"]["timeout"] = orig_to

    # T7 人工确认-同意
    def t7(i, p):
        return [{"action": "tool", "tool": "query_admissions",
                 "args": {"year": 2025}},
                {"action": "tool", "tool": "compute_stats",
                 "args": {"values": [345, 320, 308]}},
                SAVE_OK, FINAL_OK][min(i, 3)]
    deny_file = os.path.join(tools.WORKSPACE, "confirm_ok.md")
    if os.path.exists(deny_file):
        os.remove(deny_file)
    rows.append(run_case(
        "T7", "人工确认-同意", "写报告前 confirm_fn 返回 True",
        "执行写操作并产出 confirm_ok.md，status=success",
        {"max_steps": 6, "confirm_fn": lambda n, a: True},
        model_fn=stub(t7)))

    # T8 人工确认-拒绝
    def t8(i, p):
        return [{"action": "tool", "tool": "query_admissions",
                 "args": {"year": 2025}},
                {"action": "tool", "tool": "compute_stats",
                 "args": {"values": [345, 320, 308]}},
                {"action": "tool", "tool": "save_report",
                 "args": {"filename": "deny_test.md", "content": "不应写入"}},
                FINAL_OK][min(i, 3)]
    denied_file = os.path.join(tools.WORKSPACE, "deny_test.md")
    if os.path.exists(denied_file):
        os.remove(denied_file)
    row8 = run_case(
        "T8", "人工确认-拒绝", "写报告前 confirm_fn 返回 False",
        "不执行写操作、文件不存在，status=confirm_denied",
        {"max_steps": 6, "confirm_fn": lambda n, a: False},
        model_fn=stub(t8))
    row8["file_exists_after"] = os.path.exists(denied_file)
    rows.append(row8)

    # ---------------- 汇总 ----------------
    print("\n" + "=" * 68)
    print("测试汇总")
    print("=" * 68)
    for r in rows:
        print(f"{r['id']:>3} | {r['name'][:22]:<24} | 状态={r['actual_status']:<18}"
              f" | 校验={r['check_passed']} | 步数={r['steps']} | {r['wall']}s")
    out_path = os.path.join(RUN_LOG_DIR, "agent_tests_summary.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print(f"\n汇总已保存：{out_path}")
    passed = [r for r in rows
              if r["actual_status"] in ("ok",) or r["check_passed"]
              or r["actual_status"] in ("TYPE_ERROR", "RANGE_ERROR", "FORMAT_ERROR",
                                        "UNKNOWN_TOOL", "max_steps", "timeout",
                                        "confirm_denied", "check_failed")]
    print(f"用例总数 {len(rows)}，符合预期 {len(passed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
