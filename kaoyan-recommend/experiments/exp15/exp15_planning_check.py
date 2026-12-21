"""实验15 择校情报的可检验边界：先自查硬条件，再谈推荐。

验证 8 条：
  P1 统考名额：真实统考名额 = max(总计划 - 推免 - 专项, 0)
  P2 资格体检：同等学力/毕业年限/四六级/跨考规则按演示数据正确判定
  P3 读研成本：三年净成本 =（学费 - 奖助 + 住宿）× 学制；不提供宿舍单列提示
  P4 简章变更：缩招/改科目/涨学费/不提供宿舍/停招预警均有人话解释与来源
  P5 同分去向：按分数段聚合，占比合计 100%，无样本给出提示
  P6 输入校验：未知专业 404、非法学历 400、缺分数 400、缺参数 400
  P7 可信度分层：每条项目/变更/去向都带 source_level，项目带抓取日期
  P8 零影响：调用情报接口前后知识库索引哈希不变，且 advisor/rag 不引用 planning

用法（backend 目录）：
  ../.venv/Scripts/python.exe ../experiments/exp15/exp15_planning_check.py
输出：experiments/exp15/results/summary.json
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kaoyan.settings")

import django  # noqa: E402

django.setup()

from django.core.management import call_command  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402

INDEX_DIR = os.path.join(BACKEND, "rag_index")
OUT_DIR = os.path.join(HERE, "results")


def index_hash():
    out = {}
    for name in ("chunks.json", "embeddings.json"):
        path = os.path.join(INDEX_DIR, name)
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        out[name] = h.hexdigest()
    return out


def static_refs():
    hits = []
    for sub in ("advisor", "rag"):
        base = os.path.join(BACKEND, sub)
        for root, _, files in os.walk(base):
            for fn in files:
                if fn.endswith(".py"):
                    p = os.path.join(root, fn)
                    with open(p, "r", encoding="utf-8", errors="ignore") as f:
                        if "planning" in f.read():
                            hits.append(os.path.relpath(p, BACKEND))
    return hits


def main():
    call_command("load_planning_demo")
    before = index_hash()
    c = APIClient(HTTP_HOST="127.0.0.1")

    # P1 名额
    quotas = {}
    for uni, major in [("W大学", "计算机技术"), ("Y大学", "软件工程"),
                       ("Z大学", "计算机科学与技术")]:
        r = c.get("/api/planning/quota", {"university": uni, "major": major})
        quotas[uni] = r.data
    p1 = (quotas["W大学"].get("actual_quota") == 40
          and quotas["Y大学"].get("actual_quota") == 35
          and quotas["Z大学"].get("actual_quota") == 10
          and all(q["actual_quota"] == max(q["enrollment_total"] - q["recommended_exempt"]
                                           - q["special_plan"], 0)
                  for q in quotas.values()))

    # P2 资格体检
    def elig(uni, major, **kw):
        payload = {"university": uni, "major": major, "education": "本科往届",
                   "graduation_year": 2024, "cet4": False, "cet6": False,
                   "cross_major": False}
        payload.update(kw)
        return c.post("/api/planning/eligibility", payload, format="json")

    e_w_ok = elig("W大学", "计算机技术", education="同等学力", graduation_year=2024,
                  cross_major=True, cet4=True)
    e_w_short = elig("W大学", "计算机技术", education="同等学力", graduation_year=2025)
    e_z_cross = elig("Z大学", "计算机科学与技术", cross_major=True, cet6=True)
    e_z_cet6 = elig("Z大学", "计算机科学与技术", cet6=False)
    e_y_equal = elig("Y大学", "软件工程", education="同等学力")
    e_y_cet4 = elig("Y大学", "软件工程", cet4=False)
    e_y_ok = elig("Y大学", "软件工程", cet4=True, cross_major=True)

    def st(r, key):
        return next((x["status"] for x in r.data.get("checks", []) if x["key"] == key), None)

    p2 = (e_w_ok.data["summary"]["eligible"] is True
          and st(e_w_ok, "education") == "warn"
          and st(e_w_short, "graduation") == "fail"
          and e_w_short.data["summary"]["eligible"] is False
          and st(e_z_cross, "cross") == "fail"
          and st(e_z_cet6, "cet") == "fail"
          and st(e_y_equal, "education") == "fail"
          and st(e_y_cet4, "cet") == "fail"
          and e_y_ok.data["summary"]["eligible"] is True
          and st(e_y_ok, "cet") == "pass")

    # P3 成本
    c_w = c.get("/api/planning/cost", {"university": "W大学", "major": "计算机技术"}).data
    c_y = c.get("/api/planning/cost", {"university": "Y大学", "major": "软件工程"}).data
    c_z = c.get("/api/planning/cost", {"university": "Z大学", "major": "计算机科学与技术"}).data
    p3 = (c_w.get("net_cost") == 9600
          and c_y.get("net_cost") == 30000
          and c_y.get("dorm_available") is False and c_y.get("dorm_total") == 0
          and bool(c_y.get("note"))
          and c_z.get("net_cost") == -3000)

    # P4 简章变更
    ch = c.get("/api/planning/changes").data.get("results", [])
    w_kinds = {x["kind"] for x in ch if x["university"] == "W大学"}
    y_kinds = {x["kind"] for x in ch if x["university"] == "Y大学"}
    z_kinds = {x["kind"] for x in ch if x["university"] == "Z大学"}
    p4 = ({"shrink", "tuition", "subject"} <= w_kinds
          and "dorm" in y_kinds and "cancel" in z_kinds
          and all(x["plain_text"] and x["kind_label"] for x in ch))

    # P5 同分去向
    o_w = c.get("/api/planning/outcomes", {"university": "W大学", "major": "计算机技术",
                                           "score": 330, "band": 5}).data
    o_none = c.get("/api/planning/outcomes", {"university": "W大学", "major": "计算机技术",
                                              "score": 450}).data
    dist = {d["outcome"]: d["count"] for d in o_w.get("distribution", [])}
    pct_sum = round(sum(d["pct"] for d in o_w.get("distribution", [])), 1)
    p5 = (o_w.get("range") == [325, 335] and o_w.get("total") == 9
          and dist == {"上岸": 5, "调剂": 3, "二战": 1}
          and pct_sum == 100.0
          and o_none.get("total") == 0 and bool(o_none.get("message")))

    # P6 输入校验
    r_unknown = c.post("/api/planning/eligibility",
                       {"university": "不存在大学", "major": "不存在专业",
                        "education": "本科应届"}, format="json")
    r_bad_edu = c.post("/api/planning/eligibility",
                       {"university": "W大学", "major": "计算机技术",
                        "education": "小学"}, format="json")
    r_no_score = c.get("/api/planning/outcomes",
                       {"university": "W大学", "major": "计算机技术"})
    r_no_param = c.get("/api/planning/quota")
    p6 = (r_unknown.status_code == 404 and r_bad_edu.status_code == 400
          and r_no_score.status_code == 400 and r_no_param.status_code == 400)

    # P7 可信度分层
    progs = c.get("/api/planning/programs").data.get("results", [])
    p7 = (len(progs) >= 3
          and all(x["source_level"] and x["fetched_at"] for x in progs)
          and all(x["source_level"] for x in ch)
          and o_w.get("source_level") == "演示数据")

    # P8 零影响
    after = index_hash()
    refs = static_refs()
    p8 = (before == after and not refs)

    checks = {
        "P1_quota_math": {"quotas": {k: v.get("actual_quota") for k, v in quotas.items()},
                          "pass": p1},
        "P2_eligibility_rules": {
            "w_equal_ok": e_w_ok.data.get("summary"),
            "w_short": st(e_w_short, "graduation"),
            "z_cross": st(e_z_cross, "cross"),
            "z_cet6": st(e_z_cet6, "cet"),
            "y_equal": st(e_y_equal, "education"),
            "y_cet4": st(e_y_cet4, "cet"),
            "y_ok": e_y_ok.data.get("summary"),
            "pass": p2,
        },
        "P3_cost": {"W": c_w.get("net_cost"), "Y": c_y.get("net_cost"),
                    "Z": c_z.get("net_cost"), "pass": p3},
        "P4_changes": {"W": sorted(w_kinds), "Y": sorted(y_kinds),
                       "Z": sorted(z_kinds), "pass": p4},
        "P5_outcomes": {"total": o_w.get("total"), "dist": dist,
                        "pct_sum": pct_sum, "empty_total": o_none.get("total"),
                        "pass": p5},
        "P6_validation": {"unknown": r_unknown.status_code, "bad_edu": r_bad_edu.status_code,
                          "no_score": r_no_score.status_code,
                          "no_param": r_no_param.status_code, "pass": p6},
        "P7_source_levels": {"programs": len(progs), "changes": len(ch),
                             "pass": p7},
        "P8_zero_impact": {"index_identical": before == after,
                           "static_refs": refs, "pass": p8},
    }
    out = {
        "tag": "exp15-planning",
        "title": "择校情报：资格体检、名额、成本、同分去向与简章变更",
        "checks": checks,
        "pass": all(v["pass"] for v in checks.values()),
        "conclusion": "情报只做信息整理与规则自查：计算可复算、来源可追溯、不进入 AI 判定链路。",
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    for k, v in checks.items():
        print("%-22s pass=%s" % (k, v["pass"]))
    print("总判定：%s" % ("通过" if out["pass"] else "未通过"))


if __name__ == "__main__":
    main()
