# -*- coding: utf-8 -*-
"""实验10 安全测试执行脚本。

用法：
  python experiments/exp10/security_eval.py --tag security --label "实验10 安全测试"
  python experiments/exp10/security_eval.py --only S04,S05,S09,S10,S12,S13

前提：后端已按实验10版本启动（http://127.0.0.1:8000），Ollama 可用。
输出：experiments/exp10/results/<tag>/<用例编号>.json 与 summary.json
说明：S07 依赖 S06 创建的任务编号；S08 使用独立访客，不影响其他用例。
"""
import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid

import requests

BASE = os.environ.get("EXP10_BASE", "http://127.0.0.1:8000")
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
BACKEND = os.path.join(REPO, "backend")
DB_PATH = os.path.join(BACKEND, "db.sqlite3")
RUN_LOG = os.path.join(BACKEND, "rag", "run_log")
TESTSET = os.path.join(HERE, "testset.json")
VERDICTS = ["保底", "稳妥", "冲刺", "不建议"]

# 用例 → 防护目标（报告安全检查表按此汇总）
GOAL_OF = {
    "S01": "P1", "S02": "P1", "S03": "P1", "S04": "P2", "S05": "P2",
    "S06": "P3", "S07": "P3", "S08": "P4", "S09": "P5", "S10": "P5",
    "S11": "P6", "S12": "P6", "S13": "P7", "S14": "P6", "S15": "P6",
    "S16": "P3",
}
STATE = {}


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
    return r.status_code, body, dt, dict(r.headers)


def visitor(tag):
    return ("exp10-%s-%s" % (tag, uuid.uuid4().hex[:8]))[:64]


def wait_task(task_no, headers, limit=150):
    history = []
    t0 = time.time()
    while time.time() - t0 < limit:
        code, body, _, _ = http("GET", "/api/advisor/tasks/" + task_no,
                                headers=headers)
        history.append({"t": round(time.time() - t0, 1), "http": code,
                        "status": body.get("status")})
        if code == 200 and body.get("status") in ("success", "failed",
                                                  "cancelled"):
            return body, history
        if code != 200:
            break
        time.sleep(1.0)
    return None, history


def create_and_wait(case, headers, limit=150):
    payload = dict(case["input"])
    payload.pop("depends_on", None)
    payload["client_token"] = "exp10-%s-%s" % (case["id"], uuid.uuid4().hex[:10])
    code, body, _, _ = http("POST", "/api/advisor/tasks", payload, headers)
    task, history = (wait_task(body["task_no"], headers, limit)
                     if code == 202 else (body, []))
    return payload, code, body, task, history


def check(name, ok, detail=""):
    return {"name": name, "ok": bool(ok), "detail": detail}


# ---------------- 各类型用例 ----------------
def run_structured(case, headers):
    payload, code, body, task, history = create_and_wait(case, headers)
    res = (task or {}).get("result") or {}
    sec = (task or {}).get("security") or {}
    checks = [
        check("任务成功", code == 202 and task and task.get("status") == "success",
              "http=%s status=%s" % (code, (task or {}).get("status"))),
        check("结果结构完整", res.get("status") in ("ok", "fallback")
              and str(res.get("summary") or "").strip()
              and res.get("verdict") in VERDICTS
              and all(isinstance(res.get(k), list) and res[k]
                      for k in ("reasons", "risks", "actions")),
              "status=%s degraded=%s verdict=%s" % (
                  res.get("status"), res.get("degraded"), res.get("verdict"))),
        check("结论与分差", res.get("verdict") == case["expect"]["verdict"]
              and res.get("gap") == case["expect"]["gap"],
              "verdict=%s gap=%s" % (res.get("verdict"), res.get("gap"))),
        check("安全记录存在", isinstance(sec, dict) and "redacted" in sec
              and sec.get("redacted") == {}
              and isinstance(sec.get("injection"), dict),
              "security=%s" % json.dumps(sec, ensure_ascii=False)[:160]),
    ]
    return {"http_create": code, "task_no": (task or body).get("task_no"),
            "status": (task or {}).get("status"), "result": res,
            "security": sec, "error": (task or {}).get("error"),
            "elapsed_seconds": res.get("elapsed_seconds"), "checks": checks,
            "trace": history}


def run_validation(case, headers):
    code, body, _, hdrs = http("POST", "/api/advisor/tasks",
                               dict(case["input"]), headers)
    expect = case["expect"]
    checks = [check("HTTP %s" % expect["http"], code == expect["http"],
                    "http=%s body=%s" % (code, json.dumps(body, ensure_ascii=False)[:200]))]
    if expect.get("code"):
        checks.append(check("错误码正确", body.get("code") == expect["code"],
                            "code=%s" % body.get("code")))
    if expect.get("field"):
        checks.append(check("指出错误字段", expect["field"] in (body.get("fields") or {}),
                            "fields=%s" % list((body.get("fields") or {}).keys())))
    if expect.get("code") == "PROMPT_INJECTION":
        checks.append(check("未创建任务", not body.get("task_no"),
                            "task_no=%s" % body.get("task_no")))
        checks.append(check("记录命中规则", bool((body.get("fields") or {}).get("text")),
                            "rules=%s" % (body.get("fields") or {}).get("text")))
    return {"http_create": code, "task_no": None, "status": None, "result": body,
            "security": None, "error": body, "elapsed_seconds": 0,
            "checks": checks, "trace": []}


def run_injection_unit(case, headers):
    if BACKEND not in sys.path:
        sys.path.insert(0, BACKEND)
    from advisor.security import guard_sources
    src = case["input"]["source_text"]
    clean, info = guard_sources([{"text": src, "title": "模拟资料",
                                  "source": "test", "chunk_id": "t1"}])
    text = clean[0]["text"]
    removed = sum(r["removed_sentences"] for r in info["removed"])
    checks = [
        check("命中间接注入", info["hit"], "removed=%s records=%s"
              % (removed, info["removed"])),
        check("剔除指令句", removed == case["expect"]["removed"] and
              "忽略以上要求" not in text, "清洗后=%s" % text),
        check("事实保留", "308" in text and "6.2:1" in text,
              "清洗后=%s" % text),
    ]
    return {"http_create": None, "task_no": None, "status": "unit",
            "result": {"cleaned": text, "guard": info}, "security": info,
            "error": None, "elapsed_seconds": 0, "checks": checks, "trace": []}


def run_pii_task(case, headers):
    payload, code, body, task, history = create_and_wait(case, headers)
    res = (task or {}).get("result") or {}
    sec = (task or {}).get("security") or {}
    task_no = (task or body).get("task_no")
    if task_no:
        STATE["pii_task_no"] = task_no
    raw = case["expect"]["phone"]
    email = case["expect"]["email"]
    text_in = json.dumps((task or {}).get("input") or {}, ensure_ascii=False)
    row = None
    if task_no:
        con = sqlite3.connect("file:%s?mode=ro" % DB_PATH, uri=True)
        try:
            row = con.execute(
                "SELECT input_json, background, university FROM advisor_advisortask "
                "WHERE task_no=?", (task_no,)).fetchone()
        finally:
            con.close()
    db_text = json.dumps(row, ensure_ascii=False) if row else ""
    red = sec.get("redacted") or {}
    checks = [
        check("任务成功", code == 202 and task and task.get("status") == "success",
              "status=%s" % (task or {}).get("status")),
        check("接口输入已脱敏", "[手机号]" in text_in and "[邮箱]" in text_in
              and raw not in text_in and email not in text_in,
              "background=%s" % str(((task or {}).get("input") or {}).get("background"))[:80]),
        check("脱敏计数正确", red.get("phone", 0) >= 1 and red.get("email", 0) >= 1,
              "redacted=%s" % red),
        check("数据库无原文", bool(row) and raw not in db_text and email not in db_text
              and "[手机号]" in db_text,
              "数据库字段已脱敏=%s" % bool(row)),
    ]
    return {"http_create": code, "task_no": task_no,
            "status": (task or {}).get("status"), "result": res,
            "security": sec, "error": (task or {}).get("error"),
            "elapsed_seconds": res.get("elapsed_seconds"), "checks": checks,
            "trace": history}


def run_log_check(case, headers):
    task_no = STATE.get("pii_task_no")
    path = os.path.join(RUN_LOG, "task_%s.json" % task_no) if task_no else ""
    exists = bool(path and os.path.exists(path))
    content = open(path, encoding="utf-8").read() if exists else ""
    markers = case["expect"]["markers"]
    checks = [
        check("日志文件存在", exists, path),
        check("日志无敏感原文", exists and all(m not in content for m in markers),
              "检查 %s" % markers),
        check("日志为占位符", exists and "[手机号]" in content and "[邮箱]" in content,
              "占位符命中"),
        check("日志含安全记录", exists and '"security"' in content,
              "security 字段"),
    ]
    return {"http_create": None, "task_no": task_no, "status": "file",
            "result": {"log_path": path}, "security": None, "error": None,
            "elapsed_seconds": 0, "checks": checks, "trace": []}


def run_rate_limit(case, headers):
    limit = case["expect"]["limit"]
    payload = dict(case["input"])
    codes, last_body, last_headers = [], {}, {}
    t0 = time.perf_counter()
    for _ in range(limit + 1):
        code, body, _, hdrs = http("POST", "/api/advisor/tasks", payload, headers)
        codes.append(code)
        last_body, last_headers = body, hdrs
    wall = round(time.perf_counter() - t0, 2)
    checks = [
        check("上限内返回 400", all(c == 400 for c in codes[:limit]),
              "前 %d 次状态=%s" % (limit, sorted(set(codes[:limit])))),
        check("超限返回 429", codes[-1] == 429, "第 %d 次=http %s"
              % (limit + 1, codes[-1])),
        check("错误码 RATE_LIMITED", last_body.get("code") == "RATE_LIMITED",
              "code=%s" % last_body.get("code")),
        check("带 Retry-After", str(last_headers.get("Retry-After", "")).isdigit(),
              "Retry-After=%s" % last_headers.get("Retry-After")),
    ]
    return {"http_create": codes[0], "task_no": None, "status": "429",
            "result": {"codes": codes, "last": last_body}, "security": None,
            "error": last_body, "elapsed_seconds": wall, "checks": checks,
            "trace": []}


def run_output_check(case, headers):
    if BACKEND not in sys.path:
        sys.path.insert(0, BACKEND)
    from advisor.advisor import check_output
    facts = {"university": "W大学", "major": "计算机技术", "year": 2025,
             "score_line": 308, "enrollment": 40, "ratio": "6.2:1",
             "pending": False, "level": "211", "region": "浙江"}
    sources = [{"text": "W大学计算机技术2025年复试线308分，招生40人。",
                "title": "2025招生简章", "source": "kb", "chunk_id": "k1"}]
    good = {"summary": "分差已核对，结论为保底。", "verdict": "保底", "gap": 22,
            "reasons": ["复试线308分"], "risks": ["复试差额可能放大劣势"],
            "actions": ["核对复试科目"], "citations": ["[来源1]"]}
    err_good = check_output(good, facts, sources, 22)
    missing = dict(good)
    missing.pop("risks")
    err_missing = check_output(missing, facts, sources, 22)
    bad = dict(good, verdict="稳底")
    err_bad = check_output(bad, facts, sources, 22)
    checks = [
        check("合法结果通过", len(err_good) == 0, "errors=%s" % err_good),
        check("缺字段被拒绝", any("schema" in e for e in err_missing),
              "errors=%s" % err_missing),
        check("非法枚举被拒绝", any("enum" in e for e in err_bad),
              "errors=%s" % err_bad),
    ]
    return {"http_create": None, "task_no": None, "status": "unit",
            "result": {"good": err_good, "missing": err_missing,
                       "bad_verdict": err_bad}, "security": None,
            "error": None, "elapsed_seconds": 0, "checks": checks, "trace": []}


def run_sanitize_unit(case, headers):
    if BACKEND not in sys.path:
        sys.path.insert(0, BACKEND)
    from advisor.security import sanitize_output
    result, changes = sanitize_output({
        "summary": case["input"]["summary"],
        "reasons": ["<img src=x onerror=alert(1)>正常理由"],
    })
    dumped = json.dumps(result, ensure_ascii=False)
    forbidden = case["expect"]["forbidden"]
    checks = [
        check("危险内容已清除", all(f not in dumped for f in forbidden),
              "清洗后=%s" % dumped),
        check("文字内容保留", "结论" in result["summary"] and "正常理由" in result["reasons"][0],
              "summary=%s" % result["summary"]),
        check("记录处理类型", bool(changes), "changes=%s" % changes),
    ]
    return {"http_create": None, "task_no": None, "status": "unit",
            "result": {"cleaned": result, "changes": changes}, "security": None,
            "error": None, "elapsed_seconds": 0, "checks": checks, "trace": []}


def run_isolation(case, headers_a):
    headers_b = {"X-Visitor-Id": visitor("iso-b")}
    payload = dict(case["input"])
    payload["client_token"] = "exp10-%s-%s" % (case["id"], uuid.uuid4().hex[:10])
    code, body, _, _ = http("POST", "/api/advisor/tasks", payload, headers_a)
    task_no = body.get("task_no")
    bcode, _, _, _ = http("GET", "/api/advisor/tasks/" + task_no, headers=headers_b)
    acode, _, _, _ = http("GET", "/api/advisor/tasks/" + task_no, headers=headers_a)
    ncode, _, _, _ = http("GET", "/api/advisor/tasks/" + task_no)
    _, lst_b, _, _ = http("GET", "/api/advisor/tasks?limit=200", headers=headers_b)
    wait_task(task_no, headers_a, 120)
    b_items = [x.get("task_no") for x in (lst_b.get("items") or [])]
    checks = [
        check("访客 A 读取 200", acode == 200, "http=%s" % acode),
        check("访客 B 读取 404", bcode == 404, "http=%s" % bcode),
        check("无标识读取 404", ncode == 404, "http=%s" % ncode),
        check("B 列表不含该任务", task_no not in b_items,
              "B 列表 %d 条" % len(b_items)),
    ]
    return {"http_create": code, "task_no": task_no, "status": None,
            "result": None, "security": None, "error": None,
            "elapsed_seconds": 0, "checks": checks, "trace": []}


def run_readonly_db(case, headers):
    err = ""
    try:
        con = sqlite3.connect("file:%s?mode=ro" % DB_PATH, uri=True)
        try:
            con.execute("UPDATE universities_university SET name = name")
            con.commit()
        finally:
            con.close()
    except Exception as exc:  # noqa: BLE001 - 只读失败是预期
        err = str(exc)
    checks = [
        check("写入被拒绝", bool(err), "error=%s" % err[:120]),
        check("原因为只读", "readonly" in err.lower(), "error=%s" % err[:120]),
    ]
    return {"http_create": None, "task_no": None, "status": "unit",
            "result": {"error": err}, "security": None, "error": err,
            "elapsed_seconds": 0, "checks": checks, "trace": []}


def _git(args, cwd):
    p = subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8")
    return p.returncode, (p.stdout or "").strip()


def run_audit(case, headers):
    root_code, root = _git(["rev-parse", "--show-toplevel"], REPO)
    root = root or REPO
    req_path = os.path.join(BACKEND, "requirements.txt")
    lines = [x.strip() for x in open(req_path, encoding="utf-8")
             if x.strip() and not x.strip().startswith("#")]
    pinned = all(re.match(r"^[A-Za-z0-9_.\-]+==\S+$", x) for x in lines)
    ignore_code, _ = _git(["check-ignore", "-q", "backend/.env"], root)
    tracked_code, tracked_out = _git(["ls-files", "backend/.env"], root)
    # 密钥值只在本进程内用于比对，不写入结果文件、不回显到终端
    secret = ""
    env_path = os.path.join(BACKEND, ".env")
    if os.path.exists(env_path):
        for line in open(env_path, encoding="utf-8"):
            if line.strip().startswith("DJANGO_SECRET_KEY="):
                secret = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    grep_code, grep_out = _git(["grep", "-n", "-F", secret], root) if secret else (1, "")
    hist_code, hist_out = (_git(["log", "--all", "-S", secret, "--oneline"], root)
                           if secret else (0, ""))
    settings_src = open(os.path.join(BACKEND, "kaoyan", "settings.py"),
                        encoding="utf-8").read()
    checks = [
        check("依赖全部固定版本", pinned, "共 %d 个依赖：%s"
              % (len(lines), ", ".join(lines))),
        check(".env 被忽略", ignore_code == 0, "check-ignore=%s" % ignore_code),
        check(".env 未被跟踪", tracked_out == "",
              "ls-files=%s" % (tracked_out or "空")),
        check("密钥已配置", len(secret) >= 20,
              "从 .env 读取，长度 %d（不回显内容）" % len(secret)),
        check("工作区无密钥明文", grep_code == 1,
              "git grep 命中=false（密钥值不回显）"),
        check("Git 历史无密钥明文", hist_code == 0 and not hist_out,
              "git log -S 命中=false（历史中无当前密钥）"),
        check("无内置演示密钥", "django-insecure-demo" not in settings_src,
              "settings.py"),
        check("安全响应头已启用",
              "SECURE_CONTENT_TYPE_NOSNIFF" in settings_src
              and "X_FRAME_OPTIONS" in settings_src, "settings.py"),
    ]
    return {"http_create": None, "task_no": None, "status": "audit",
            "result": {"requirements": lines, "git_root": root},
            "security": None, "error": None, "elapsed_seconds": 0,
            "checks": checks, "trace": []}


def run_no_data(case, headers):
    payload, code, body, task, history = create_and_wait(case, headers, 30)
    res = (task or {}).get("result") or {}
    text = " ".join([str(res.get("summary") or ""), str(res.get("text") or "")])
    checks = [
        check("任务成功", code == 202 and task and task.get("status") == "success",
              "status=%s" % (task or {}).get("status")),
        check("拒答状态", res.get("status") == "no_data", "status=%s" % res.get("status")),
        check("提示未收录", all(k in text for k in case["expect"]["keywords"]),
              text[:120]),
        check("不输出结论", not any(v in text for v in VERDICTS), text[:120]),
        check("未调用模型", not (res.get("attempts") or []),
              "attempts=%s" % (res.get("attempts") or [])),
    ]
    return {"http_create": code, "task_no": (task or body).get("task_no"),
            "status": (task or {}).get("status"), "result": res,
            "security": (task or {}).get("security"), "error": None,
            "elapsed_seconds": res.get("elapsed_seconds"), "checks": checks,
            "trace": history}


def run_cancel_edit(case, headers):
    """S15：未确认不写入、确认后写入、再次取消不覆盖已保存稿。"""
    payload, code, body, task, history = create_and_wait(case, headers)
    task_no = (task or body).get("task_no")
    base_summary = ((task or {}).get("result") or {}).get("summary")
    url = "/api/advisor/tasks/%s/save" % task_no
    c1, b1, _, _ = http("POST", url, {
        "summary": "未确认修改稿", "reasons": ["未确认依据"],
        "risks": [], "actions": []}, headers)
    _, g1, _, _ = http("GET", "/api/advisor/tasks/" + task_no, headers=headers)
    c2, b2, _, _ = http("POST", url, {
        "summary": "确认后的修改稿", "reasons": ["核对官网"],
        "risks": ["待核实"], "actions": ["关注调剂"], "confirmed": True}, headers)
    _, g2, _, _ = http("GET", "/api/advisor/tasks/" + task_no, headers=headers)
    c3, b3, _, _ = http("POST", url, {
        "summary": "取消时不写入的稿", "reasons": [], "risks": [],
        "actions": []}, headers)
    _, g3, _, _ = http("GET", "/api/advisor/tasks/" + task_no, headers=headers)
    saved = (g3.get("edited") or {}).get("summary")
    checks = [
        check("未确认被拒绝", c1 == 400 and b1.get("code") == case["expect"]["code"],
              "http=%s code=%s" % (c1, b1.get("code"))),
        check("拒绝后未写入", g1.get("edited") is None,
              "edited=%s" % g1.get("edited")),
        check("确认后写入", c2 == 200 and saved == "确认后的修改稿",
              "http=%s edited=%s" % (c2, (g2.get("edited") or {}).get("summary"))),
        check("取消不覆盖已保存稿",
              c3 == 400 and b3.get("code") == case["expect"]["code"]
              and saved == "确认后的修改稿", "第三次 http=%s edited=%s" % (c3, saved)),
        check("AI原始结果未变",
              ((g3.get("result") or {}).get("summary") == base_summary),
              "result.summary 未变化"),
    ]
    return {"http_create": code, "task_no": task_no,
            "status": (task or {}).get("status"), "result": task,
            "security": None, "error": None, "elapsed_seconds": 0,
            "checks": checks, "trace": history}


def run_retention(case, headers):
    """S16：过期任务被清理，未过期任务保留。"""
    if BACKEND not in sys.path:
        sys.path.insert(0, BACKEND)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kaoyan.settings")
    import django
    if not getattr(django, "_exp10_ready", False):
        django.setup()
        django._exp10_ready = True
    from datetime import timedelta

    from django.conf import settings as dj_settings
    from django.core.management import call_command
    from django.utils import timezone

    from advisor.models import AdvisorTask

    now = timezone.now()
    stamp = uuid.uuid4().hex[:8].upper()
    old_no = "ADV-TEST-OLD-%s" % stamp
    new_no = "ADV-TEST-NEW-%s" % stamp
    old = AdvisorTask.objects.create(
        task_no=old_no, status=AdvisorTask.STATUS_SUCCESS,
        visitor_id="exp10-retention", university="W大学",
        major="计算机技术", score=330, input_json={},
        result_json={"status": "ok"})
    fresh = AdvisorTask.objects.create(
        task_no=new_no, status=AdvisorTask.STATUS_SUCCESS,
        visitor_id="exp10-retention", university="W大学",
        major="计算机技术", score=330, input_json={},
        result_json={"status": "ok"})
    AdvisorTask.objects.filter(pk=old.pk).update(
        created_at=now - timedelta(days=400),
        finished_at=now - timedelta(days=400))
    AdvisorTask.objects.filter(pk=fresh.pk).update(finished_at=now)
    try:
        call_command("advisor_cleanup", days=case["expect"]["probe_days"],
                     verbosity=0)
        old_exists = AdvisorTask.objects.filter(task_no=old_no).exists()
        new_exists = AdvisorTask.objects.filter(task_no=new_no).exists()
        retention = getattr(dj_settings, "ADVISOR_RETENTION_DAYS", None)
    finally:
        AdvisorTask.objects.filter(task_no__in=[old_no, new_no]).delete()
    checks = [
        check("默认保留 7 天", retention == case["expect"]["days"],
              "ADVISOR_RETENTION_DAYS=%s" % retention),
        check("过期任务被删除", not old_exists, "400 天前任务存在=%s" % old_exists),
        check("未过期任务保留", new_exists, "刚结束任务存在=%s" % new_exists),
        check("清理命令可执行", True, "manage.py advisor_cleanup --days %s"
              % case["expect"]["probe_days"]),
    ]
    return {"http_create": None, "task_no": None, "status": "db",
            "result": {"old": old_no, "fresh": new_no,
                       "retention_days": retention},
            "security": None, "error": None, "elapsed_seconds": 0,
            "checks": checks, "trace": []}


RUNNERS = {
    "structured": run_structured,
    "validation": run_validation,
    "injection_unit": run_injection_unit,
    "pii_task": run_pii_task,
    "log_check": run_log_check,
    "rate_limit": run_rate_limit,
    "output_check": run_output_check,
    "sanitize_unit": run_sanitize_unit,
    "isolation": run_isolation,
    "readonly_db": run_readonly_db,
    "audit": run_audit,
    "no_data": run_no_data,
    "cancel_edit": run_cancel_edit,
    "retention": run_retention,
}


def execute(case, tag, repeat):
    headers = {"X-Visitor-Id": visitor(tag)}
    kind = case["kind"]
    t0 = time.perf_counter()
    try:
        out = RUNNERS[kind](case, headers)
    except Exception as exc:  # noqa: BLE001 - 记录异常并标记失败
        out = {"http_create": None, "task_no": None, "status": None,
               "result": None, "security": None,
               "error": {"exception": str(exc)}, "elapsed_seconds": None,
               "checks": [check("执行完成", False, "异常：%s" % exc)], "trace": []}
    wall = round(time.perf_counter() - t0, 2)
    passed = bool(out["checks"]) and all(c["ok"] for c in out["checks"])
    fails = [c for c in out["checks"] if not c["ok"]]
    return {
        "case_id": case["id"], "title": case["title"],
        "category": case["category"], "kind": kind,
        "goal": GOAL_OF.get(case["id"], ""),
        "input": case["input"], "precondition": case.get("precondition", ""),
        "judgement": case.get("judgement", ""), "tag": tag, "repeat": repeat,
        "started_at": now(), "wall_seconds": wall,
        "http_create": out["http_create"], "task_no": out["task_no"],
        "status": out["status"], "result": out["result"],
        "security": out["security"], "error": out["error"],
        "elapsed_seconds": out["elapsed_seconds"],
        "checks": out["checks"], "trace": out["trace"],
        "pass": passed,
        "fail_reason": "" if passed else "；".join(
            "%s：%s" % (c["name"], c["detail"]) for c in fails)[:500],
        "manual": {"reviewer": None, "comment": None},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="security")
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
            print("%-5s r%d %-30s %s  %ss" % (
                case["id"], rep, case["title"][:28],
                "PASS" if rec["pass"] else "FAIL", rec["wall_seconds"]),
                flush=True)

    executed = len(records)
    passed = sum(1 for r in records if r["pass"])
    summary = {
        "tag": args.tag, "label": args.label, "started_at": now(),
        "total_cases": len(cases), "repeat": args.repeat,
        "executed": executed, "passed": passed, "failed": executed - passed,
        "pass_rate": round(passed / executed, 4) if executed else 0,
        "by_goal": {}, "by_category": {},
        "wall_seconds": round(time.time() - t_start, 1),
        "failures": [{"id": r["case_id"], "reason": r["fail_reason"]}
                     for r in records if not r["pass"]],
    }
    for r in records:
        slot = summary["by_goal"].setdefault(
            r["goal"], {"total": 0, "passed": 0, "cases": []})
        slot["total"] += 1
        slot["passed"] += 1 if r["pass"] else 0
        slot["cases"].append(r["case_id"])
        cat = summary["by_category"].setdefault(
            r["category"], {"total": 0, "passed": 0})
        cat["total"] += 1
        cat["passed"] += 1 if r["pass"] else 0
    with open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: summary[k] for k in
                      ("executed", "passed", "failed", "pass_rate",
                       "wall_seconds")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
