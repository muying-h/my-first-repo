"""实验7 核心 AI 能力：报考可行性顾问（v0.9 初版）。

初版链路：考生画像 → 拼接提问 → 复用实验5 的检索+生成（rag.answer.ask）
          → 返回自由文本回答，无结构化字段、无程序校验、无拒答分支。

v1.0 将在此基础上加入结构化输出、程序校验与回退（见迭代记录）。
"""
import json
import os
import re
import sqlite3
import time

from advisor import config as C
from advisor.prompts import DIRECT_TEMPLATE
from rag import llm_client
from rag.search import search  # noqa: F401  （初版沿用实验5检索）

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BACKEND, "db.sqlite3")
RUN_LOG = os.path.join(BACKEND, "rag", "run_log")

SQL = """
SELECT u.name, u.level, u.region, m.name, m.degree_type, m.exam_subjects,
       a.year, a.score_line, a.ratio, a.enrollment, a.pending
FROM universities_university u
JOIN universities_major m ON m.university_id = u.university_id
JOIN universities_admission a ON a.major_id = m.major_id
WHERE u.name = ? AND m.name = ?
"""


def rule_verdict(gap):
    """程序判定规则：与 config.py 的阈值一一对应。"""
    if gap >= C.GAP_SAFE:
        return "保底"
    if gap >= C.GAP_MATCH:
        return "稳妥"
    if gap >= C.GAP_RISK:
        return "冲刺"
    return "不建议"


def lookup(university, major):
    """只读查询样例库中的院校-专业-2025 分数线记录；查不到返回 None。"""
    if not (university and major):
        return None
    con = sqlite3.connect("file:%s?mode=ro" % DB_PATH, uri=True)
    try:
        row = con.execute(SQL, (university, major)).fetchone()
    finally:
        con.close()
    if not row:
        return None
    keys = ["university", "level", "region", "major", "degree_type",
            "exam_subjects", "year", "score_line", "ratio", "enrollment",
            "pending"]
    return dict(zip(keys, row))


def format_facts(f):
    ratio = "待核实" if f["pending"] else (f["ratio"] or "无")
    return (f"院校：{f['university']}（{f['level']}，{f['region']}）\n"
            f"专业：{f['major']}（{f['degree_type']}，{f['year']}年）\n"
            f"复试线：{f['score_line']} 分；报录比：{ratio}；"
            f"招生人数：{f['enrollment']} 人\n"
            f"初试科目：{f['exam_subjects']}")


def build_query(p):
    if p.get("target_university") and p.get("target_major"):
        return ("%s%s 复试线 报录比 招生人数 考试科目 学费 学制 复试比例"
                % (p["target_university"], p["target_major"]))
    return p.get("question", "")


def profile_text(p):
    if p.get("question"):
        return p["question"]
    parts = ["目标院校：%s" % p.get("target_university", "未提供"),
             "目标专业：%s" % p.get("target_major", "未提供"),
             "初试预估分：%s" % p.get("score", "未提供"),
             "本科背景：%s" % p.get("background", "未提供"),
             "意向地区：%s" % p.get("region", "未提供")]
    return "；".join(parts)


def _numbers(text):
    return re.findall(r"\d+(?:\.\d+)?", text or "")


def _save(result, tag="advisor"):
    try:
        os.makedirs(RUN_LOG, exist_ok=True)
        path = os.path.join(RUN_LOG,
                            "%s_%s.json" % (tag, time.strftime("%m%d_%H%M%S")))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        result["log_path"] = path
    except OSError:
        pass


# ---------------- v0.9 初版：复用实验5 链路 ----------------
def advise_v09(profile, verbose=False, save_log=True):
    """初版：检索 + 自由文本回答（无结构化、无校验）。"""
    from rag.answer import ask
    question = profile_text(profile)
    r = ask(question, verbose=verbose, save_log=False)
    out = {"version": "v0.9", "input": profile,
           "status": "ok" if r.get("ok") else "error",
           "sufficient": r.get("sufficient"),
           "text": r.get("answer") or r.get("error"),
           "calls": 1,
           "tokens": (r.get("meta") or {}).get("eval_count"),
           "elapsed_seconds": r.get("elapsed_seconds")}
    if save_log:
        _save(out, tag="advisor_v09")
    return out


# ---------------- 基线 B1：直接调用模型（不检索） ----------------
def direct_baseline(profile, verbose=False, save_log=True):
    prompt = DIRECT_TEMPLATE.format(profile=profile_text(profile))
    gen = llm_client.generate(prompt, model=C.GEN_MODEL,
                              temperature=C.TEMPERATURE,
                              num_predict=C.NUM_PREDICT,
                              timeout=C.REQUEST_TIMEOUT)
    out = {"version": "direct", "input": profile,
           "status": "ok" if gen["ok"] else "error",
           "text": gen.get("text") or gen.get("error"),
           "calls": 1,
           "tokens": (gen.get("meta") or {}).get("eval_count"),
           "elapsed_seconds": (gen.get("meta") or {}).get("wall_seconds")}
    if save_log:
        _save(out, tag="advisor_direct")
    return out


# ---------------- 基线 B0：无 AI 规则 ----------------
def rule_baseline(profile, verbose=False, save_log=True):
    t0 = time.perf_counter()
    p = profile
    if p.get("question") or p.get("score") in (None, ""):
        out = {"version": "rule", "input": p, "status": "need_info",
               "text": "信息不足：需要提供目标院校、目标专业与初试预估分。",
               "calls": 0, "tokens": 0}
    else:
        f = lookup(p.get("target_university"), p.get("target_major"))
        if not f:
            out = {"version": "rule", "input": p, "status": "no_data",
                   "text": "样例库未收录该院校/专业，无法判断。",
                   "calls": 0, "tokens": 0}
        else:
            gap = int(p["score"]) - int(f["score_line"])
            v = rule_verdict(gap)
            risk = "报录比待核实" if f["pending"] else "报录比 %s" % f["ratio"]
            out = {"version": "rule", "input": p, "status": "ok",
                   "verdict": v, "gap": gap,
                   "text": "%s：%s%s复试线 %d 分，分差 %d 分；%s；结论：%s"
                           % (f["university"], f["major"], f["year"],
                              f["score_line"], gap, risk, v),
                   "calls": 0, "tokens": 0}
    out["elapsed_seconds"] = round(time.perf_counter() - t0, 2)
    if save_log:
        _save(out, tag="advisor_rule")
    return out
