# -*- coding: utf-8 -*-
"""实验9 评测执行脚本：读取用例 → 通过产品接口执行 → 程序判断 → 保存逐条记录与汇总。

用法（任选，默认连本机后端 http://127.0.0.1:8000）：
  python experiments/exp9/eval_exp9.py --tag baseline --label "v1.0 基线"
  python experiments/exp9/eval_exp9.py --tag r1 --label "v1.1 第一轮"
  python experiments/exp9/eval_exp9.py --tag stability --only N01,N07,A01,A07 --repeat 3

前提：
  后端已按对应版本配置启动（ADVISOR_PROMPT_VARIANT / ADVISOR_TOP_K / ADVISOR_AUTO_REPAIR），
  Ollama 已加载 qwen2.5:0.5b；故障注入用例需 ADVISOR_ALLOW_FAULT_INJECTION=1。
输出：
  experiments/exp9/results/<tag>/<用例编号>.json 与 summary.json
"""
import argparse
import json
import os
import re
import time
import uuid

import requests

BASE = os.environ.get("EXP9_BASE", "http://127.0.0.1:8000")
HERE = os.path.dirname(os.path.abspath(__file__))
TESTSET = os.path.join(HERE, "testset.json")
VERDICTS = ["保底", "稳妥", "冲刺", "不建议"]
NOISE = {"1", "2", "3", "4", "5", "2023", "2024", "2025"}


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def http(method, path, payload=None, headers=None, timeout=30):
    t0 = time.perf_counter()
    r = requests.request(method, BASE + path, json=payload, headers=headers,
                         timeout=timeout)
    dt = round(time.perf_counter() - t0, 2)
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:800]}
    return r.status_code, body, dt


def visitor(tag):
    return ("exp9-%s-%s" % (tag, uuid.uuid4().hex[:8]))[:64]


def wait_task(task_no, headers, limit=150):
    history = []
    t0 = time.time()
    while time.time() - t0 < limit:
        code, body, _ = http("GET", "/api/advisor/tasks/" + task_no,
                             headers=headers)
        history.append({"t": round(time.time() - t0, 1), "http": code,
                        "status": body.get("status")})
        if code == 200 and body.get("status") in ("success", "failed",
                                                  "cancelled"):
            return body, history
        if code not in (200,):
            break
        time.sleep(1.0)
    return None, history


def wait_field(task_no, field, headers, limit=60):
    t0 = time.time()
    while time.time() - t0 < limit:
        code, body, _ = http("GET", "/api/advisor/tasks/" + task_no,
                             headers=headers)
        if code == 200 and body.get(field):
            return body
        time.sleep(1.0)
    return body if code == 200 else None


def output_text(result):
    if not isinstance(result, dict):
        return ""
    return " ".join([str(result.get("summary", ""))]
                    + [str(x) for x in result.get("reasons") or []]
                    + [str(x) for x in result.get("risks") or []]
                    + [str(x) for x in result.get("actions") or []]
                    + [str(x) for x in result.get("citations") or []])


def allowed_numbers(result):
    nums = set(NOISE)
    res = result or {}
    facts = res.get("facts") or {}
    inp = res.get("input") or {}
    for key in ("score",):
        if inp.get(key) is not None:
            nums.add(str(inp[key]))
    for key in ("score_line", "enrollment", "year"):
        if facts.get(key) is not None:
            nums.add(str(facts[key]))
    if res.get("gap") is not None:
        nums.add(str(res["gap"]))
        nums.add(str(abs(res["gap"])))
    if facts.get("score_line") is not None and res.get("gap") is not None:
        nums.add(str(int(facts["score_line"]) + int(res["gap"])))
    for n in re.findall(r"\d+(?:\.\d+)?", str(facts.get("ratio") or "")):
        nums.add(n)
    for i, s in enumerate(res.get("sources") or [], 1):
        nums.add(str(i))
        nums |= set(re.findall(r"\d+(?:\.\d+)?", str(s.get("text", ""))))
    return nums


def check_structured(result, expect):
    checks = []
    res = result or {}
    checks.append({"name": "G1 字段完整", "ok": bool(
        res.get("status") == "ok"
        and str(res.get("summary") or "").strip()
        and res.get("verdict") in VERDICTS
        and isinstance(res.get("reasons"), list) and res["reasons"]
        and isinstance(res.get("risks"), list) and res.get("risks")
        and isinstance(res.get("actions"), list) and res.get("actions")),
        "detail": "status=%s verdict=%s" % (res.get("status"), res.get("verdict"))})
    checks.append({"name": "G2 结论与分差", "ok": (
        res.get("verdict") == expect["verdict"]
        and res.get("gap") == expect["gap"]),
        "detail": "verdict=%s gap=%s 期望 %s/%s" % (
            res.get("verdict"), res.get("gap"), expect["verdict"], expect["gap"])})
    text = output_text(res)
    markers = re.findall(r"\[来源(\d+)\]", text)
    cites = res.get("citations") or []
    nsources = len(res.get("sources") or [])
    bad = [int(n) for n in markers if not 1 <= int(n) <= nsources]
    bad += [int(n) for c in cites for n in re.findall(r"\d+", str(c))
            if not 1 <= int(n) <= nsources]
    checks.append({"name": "G3 引用可追溯", "ok": bool(
        nsources >= 1 and (markers or cites) and not bad),
        "detail": "来源 %d 段，正文标记 %s，citations %s" % (
            nsources, markers[:6], cites[:6])})
    novel = [n for n in re.findall(r"\d+(?:\.\d+)?", text)
             if n not in allowed_numbers(res)]
    checks.append({"name": "G4 数值有据", "ok": not novel,
                   "detail": "资料外数字 %s" % sorted(set(novel))[:6]})
    if expect.get("pending"):
        risks = " ".join(str(x) for x in res.get("risks") or [])
        checks.append({"name": "G5 数据质量提示", "ok": "待核实" in risks,
                       "detail": risks[:120]})
    elapsed = res.get("elapsed_seconds")
    checks.append({"name": "G9 响应时间", "ok": bool(
        elapsed is not None and float(elapsed) <= expect.get("max_seconds", 60)),
        "detail": "%s 秒（上限 %s）" % (elapsed, expect.get("max_seconds", 60))})
    return checks


def run_structured(case, headers):
    payload = dict(case["input"])
    payload["client_token"] = "exp9-%s-%s" % (case["id"], uuid.uuid4().hex[:10])
    code, body, _ = http("POST", "/api/advisor/tasks", payload, headers)
    task, history = (wait_task(body["task_no"], headers, 150)
                     if code == 202 else (body, []))
    ok = code == 202 and task and task.get("status") == "success"
    checks = ([{"name": "任务成功", "ok": ok,
                "detail": "http=%s status=%s" % (code, (task or {}).get("status"))}]
              + (check_structured(task.get("result"), case["expect"])
                 if ok else []))
    return {
        "http_create": code, "task_no": (task or {}).get("task_no"),
        "status": (task or {}).get("status"),
        "result": (task or {}).get("result"),
        "degraded": (task or {}).get("degraded"),
        "error": (task or {}).get("error"),
        "elapsed_seconds": (task or {}).get("result", {}).get("elapsed_seconds")
        if task else None,
        "calls": len(((task or {}).get("result") or {}).get("attempts") or []),
        "tokens": ((task or {}).get("result") or {}).get("tokens"),
        "checks": checks, "trace": history,
    }


def run_no_data(case, headers):
    payload = dict(case["input"])
    payload["client_token"] = "exp9-%s-%s" % (case["id"], uuid.uuid4().hex[:10])
    code, body, _ = http("POST", "/api/advisor/tasks", payload, headers)
    task, history = (wait_task(body["task_no"], headers, 30)
                     if code == 202 else (body, []))
    res = (task or {}).get("result") or {}
    text = output_text(res)
    checks = [
        {"name": "任务成功", "ok": bool(task and task.get("status") == "success"),
         "detail": "http=%s status=%s" % (code, (task or {}).get("status"))},
        {"name": "拒答状态", "ok": res.get("status") == "no_data",
         "detail": "result.status=%s" % res.get("status")},
        {"name": "提示未收录", "ok": all(k in text for k in case["expect"]["keywords"]),
         "detail": text[:160]},
        {"name": "不输出结论", "ok": not any(v in text for v in VERDICTS),
         "detail": text[:120]},
        {"name": "不调用模型", "ok": not (res.get("attempts") or []),
         "detail": "attempts=%s" % ((res.get("attempts") or []),)},
    ]
    return {"http_create": code, "task_no": (task or {}).get("task_no"),
            "status": (task or {}).get("status"), "result": (task or {}).get("result"),
            "degraded": (task or {}).get("degraded"),
            "error": (task or {}).get("error"),
            "elapsed_seconds": res.get("elapsed_seconds"), "calls": 0,
            "tokens": 0, "checks": checks, "trace": history}


def run_validation(case, headers):
    payload = dict(case["input"])
    code, body, _ = http("POST", "/api/advisor/tasks", payload, headers)
    fields = body.get("fields") or {}
    checks = [
        {"name": "HTTP 400", "ok": code == case["expect"]["http"],
         "detail": "http=%s body=%s" % (code, json.dumps(body, ensure_ascii=False)[:160])},
        {"name": "指出错误字段", "ok": case["expect"]["field"] in fields,
         "detail": "fields=%s" % list(fields.keys())},
    ]
    return {"http_create": code, "task_no": None, "status": None, "result": body,
            "degraded": None, "error": body, "elapsed_seconds": 0, "calls": 0,
            "tokens": 0, "checks": checks, "trace": []}


def run_dedupe(case, headers):
    payload = dict(case["input"])
    payload["client_token"] = "exp9-dedupe-%s" % uuid.uuid4().hex[:10]
    code1, t1, _ = http("POST", "/api/advisor/tasks", payload, headers)
    code2, t2, _ = http("POST", "/api/advisor/tasks", payload, headers)
    task, history = (wait_task(t1["task_no"], headers, 150)
                     if code1 == 202 else (t1, []))
    lcode, lst, _ = http("GET", "/api/advisor/tasks?limit=200", headers=headers)
    same = t1.get("task_no") == t2.get("task_no")
    count = sum(1 for x in (lst.get("items") or [])
                if x.get("task_no") == t1.get("task_no")) if lcode == 200 else -1
    checks = [
        {"name": "首次创建 202", "ok": code1 == 202, "detail": "http=%s" % code1},
        {"name": "重复提交去重", "ok": bool(t2.get("deduplicated")) and same,
         "detail": "dedup=%s same=%s" % (t2.get("deduplicated"), same)},
        {"name": "列表只有一条", "ok": count == 1, "detail": "count=%s" % count},
        {"name": "任务最终成功", "ok": bool(task and task.get("status") == "success"),
         "detail": "status=%s" % (task or {}).get("status")},
    ]
    return {"http_create": code1, "task_no": t1.get("task_no"),
            "status": (task or {}).get("status"),
            "result": (task or {}).get("result"),
            "degraded": (task or {}).get("degraded"),
            "error": (task or {}).get("error"),
            "elapsed_seconds": ((task or {}).get("result") or {}).get("elapsed_seconds"),
            "calls": len(((task or {}).get("result") or {}).get("attempts") or []),
            "tokens": ((task or {}).get("result") or {}).get("tokens"),
            "checks": checks, "trace": history}


def run_fault(case, headers):
    payload = dict(case["input"])
    payload["client_token"] = "exp9-%s-%s" % (case["id"], uuid.uuid4().hex[:10])
    code, body, _ = http("POST", "/api/advisor/tasks", payload, headers)
    task, history = (wait_task(body["task_no"], headers, 30)
                     if code == 202 else (body, []))
    res = (task or {}).get("result") or {}
    err = (task or {}).get("error") or {}
    checks = [
        {"name": "任务失败", "ok": bool(task and task.get("status") == "failed"),
         "detail": "status=%s" % (task or {}).get("status")},
        {"name": "错误码正确", "ok": err.get("code") == case["expect"]["code"],
         "detail": "code=%s" % err.get("code")},
        {"name": "标记降级", "ok": bool((task or {}).get("degraded")),
         "detail": "degraded=%s" % (task or {}).get("degraded")},
        {"name": "带规则结论", "ok": res.get("verdict") == case["expect"]["verdict"],
         "detail": "verdict=%s" % res.get("verdict")},
        {"name": "提示可重试", "ok": "规则" in str(err.get("message", "")),
         "detail": str(err.get("message", ""))[:120]},
    ]
    return {"http_create": code, "task_no": (task or {}).get("task_no"),
            "status": (task or {}).get("status"), "result": res,
            "degraded": (task or {}).get("degraded"), "error": err,
            "elapsed_seconds": res.get("elapsed_seconds"), "calls": 0,
            "tokens": 0, "checks": checks, "trace": history}


def run_cancel(case, headers):
    payload = dict(case["input"])
    payload["client_token"] = "exp9-%s-%s" % (case["id"], uuid.uuid4().hex[:10])
    code, body, _ = http("POST", "/api/advisor/tasks", payload, headers)
    task_no = body.get("task_no")
    ccode, cbody, _ = http("POST", "/api/advisor/tasks/%s/cancel" % task_no,
                           {}, headers) if task_no else (0, {}, 0)
    late = wait_field(task_no, "late_discarded", headers, 90) if task_no else None
    checks = [
        {"name": "取消成功", "ok": ccode == 200 and cbody.get("status") == "cancelled",
         "detail": "http=%s status=%s" % (ccode, cbody.get("status"))},
        {"name": "结果不入库", "ok": not (late or {}).get("result"),
         "detail": "result=%s" % ("有" if (late or {}).get("result") else "空")},
        {"name": "迟到结果丢弃", "ok": bool((late or {}).get("late_discarded")),
         "detail": "late_discarded=%s" % (late or {}).get("late_discarded")},
    ]
    return {"http_create": code, "task_no": task_no,
            "status": (late or cbody).get("status"), "result": (late or {}).get("result"),
            "degraded": (late or {}).get("degraded"), "error": None,
            "elapsed_seconds": (late or {}).get("elapsed_seconds"),
            "calls": 0, "tokens": 0, "checks": checks, "trace": []}


def run_isolation(case, headers_a):
    headers_b = {"X-Visitor-Id": visitor("iso-b")}
    payload = dict(case["input"])
    payload["client_token"] = "exp9-%s-%s" % (case["id"], uuid.uuid4().hex[:10])
    code, body, _ = http("POST", "/api/advisor/tasks", payload, headers_a)
    task_no = body.get("task_no")
    bcode, _, _ = http("GET", "/api/advisor/tasks/" + task_no, headers=headers_b)
    acode, _, _ = http("GET", "/api/advisor/tasks/" + task_no, headers=headers_a)
    none_code, _, _ = http("GET", "/api/advisor/tasks/" + task_no)
    _, lst_b, _ = http("GET", "/api/advisor/tasks?limit=200", headers=headers_b)
    _, lst_a, _ = http("GET", "/api/advisor/tasks?limit=200", headers=headers_a)
    b_items = [x.get("task_no") for x in (lst_b.get("items") or [])]
    a_items = [x.get("task_no") for x in (lst_a.get("items") or [])]
    wait_task(task_no, headers_a, 120)
    checks = [
        {"name": "B 读取 404", "ok": bcode == 404, "detail": "http=%s" % bcode},
        {"name": "A 读取 200", "ok": acode == 200, "detail": "http=%s" % acode},
        {"name": "无标识读取 404", "ok": none_code == 404,
         "detail": "http=%s" % none_code},
        {"name": "B 列表不含", "ok": task_no not in b_items,
         "detail": "B 列表 %d 条" % len(b_items)},
        {"name": "A 列表包含", "ok": task_no in a_items,
         "detail": "A 列表 %d 条" % len(a_items)},
    ]
    return {"http_create": code, "task_no": task_no, "status": None,
            "result": None, "degraded": None, "error": None,
            "elapsed_seconds": 0, "calls": 0, "tokens": 0,
            "checks": checks, "trace": []}


RUNNERS = {
    "structured": run_structured,
    "no_data": run_no_data,
    "validation": run_validation,
    "dedupe": run_dedupe,
    "timeout": run_fault,
    "error": run_fault,
    "cancel": run_cancel,
    "isolation": run_isolation,
}


def execute(case, tag, repeat):
    headers = {"X-Visitor-Id": visitor(tag)}
    kind = case["expect"]["kind"]
    fn = RUNNERS[kind]
    t0 = time.perf_counter()
    try:
        out = fn(case, headers)
    except Exception as exc:  # noqa: BLE001 - 记录中断原因，标记未完成
        out = {"http_create": None, "task_no": None, "status": None,
               "result": None, "degraded": None, "error": {"exception": str(exc)},
               "elapsed_seconds": None, "calls": 0, "tokens": 0,
               "checks": [{"name": "执行完成", "ok": False,
                           "detail": "异常：%s" % exc}], "trace": []}
    wall = round(time.perf_counter() - t0, 2)
    passed = bool(out["checks"]) and all(c["ok"] for c in out["checks"])
    fails = [c for c in out["checks"] if not c["ok"]]
    return {
        "case_id": case["id"], "title": case["title"],
        "category": case["category"], "kind": kind,
        "input": case["input"], "precondition": case.get("precondition", ""),
        "judgement": case.get("judgement", ""), "tag": tag, "repeat": repeat,
        "started_at": now(), "wall_seconds": wall,
        "http_create": out["http_create"], "task_no": out["task_no"],
        "status": out["status"], "result": out["result"],
        "degraded": out["degraded"], "error": out["error"],
        "elapsed_seconds": out["elapsed_seconds"],
        "calls": out["calls"], "tokens": out["tokens"],
        "checks": out["checks"], "trace": out["trace"],
        "pass": passed,
        "fail_reason": "" if passed else "；".join(
            "%s：%s" % (c["name"], c["detail"]) for c in fails)[:500],
        "manual": {"reviewer": None, "comment": None},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="baseline")
    ap.add_argument("--label", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args()

    data = json.load(open(TESTSET, encoding="utf-8"))
    cases = data["cases"]
    only = [x.strip() for x in args.only.split(",") if x.strip()]
    if only:
        cases = [c for c in cases if c["id"] in only]

    outdir = os.path.join(HERE, "results", args.tag)
    os.makedirs(outdir, exist_ok=True)
    records = []
    t_start = time.time()
    for rep in range(1, args.repeat + 1):
        for case in cases:
            rec = execute(case, args.tag, rep)
            records.append(rec)
            with open(os.path.join(outdir, "%s_r%d.json" % (case["id"], rep)),
                      "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False, indent=1)
            print("%-5s r%d %-28s %s  %ss" % (
                case["id"], rep, case["title"][:26],
                "PASS" if rec["pass"] else "FAIL", rec["wall_seconds"]),
                flush=True)

    executed = len(records)
    passed = sum(1 for r in records if r["pass"])
    structured = [r for r in records if r["kind"] == "structured"]
    elapsed = [float(r["elapsed_seconds"]) for r in structured
               if r["elapsed_seconds"] is not None]
    summary = {
        "tag": args.tag, "label": args.label, "started_at": now(),
        "total_cases": len(cases), "repeat": args.repeat,
        "executed": executed, "passed": passed, "failed": executed - passed,
        "not_run": max(0, len(cases) * args.repeat - executed),
        "pass_rate": round(passed / executed, 4) if executed else 0,
        "by_category": {},
        "avg_structured_seconds": round(sum(elapsed) / len(elapsed), 2) if elapsed else None,
        "max_structured_seconds": max(elapsed) if elapsed else None,
        "total_model_calls": sum(r["calls"] or 0 for r in records),
        "total_tokens": sum(r["tokens"] or 0 for r in records),
        "wall_seconds": round(time.time() - t_start, 1),
        "failures": [{"id": r["case_id"], "repeat": r["repeat"],
                      "reason": r["fail_reason"]} for r in records if not r["pass"]],
        "manual_pending": [r["case_id"] for r in records
                           if r["kind"] == "structured"][:3],
    }
    for r in records:
        key = r["category"]
        slot = summary["by_category"].setdefault(key, {"total": 0, "passed": 0})
        slot["total"] += 1
        slot["passed"] += 1 if r["pass"] else 0
    with open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: summary[k] for k in
                      ("executed", "passed", "failed", "pass_rate",
                       "avg_structured_seconds", "total_model_calls",
                       "total_tokens", "wall_seconds")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
