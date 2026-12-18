"""实验11-B 不确定性按层归因 + 归因混淆矩阵。

主张：不给用户一个“置信度分数”，而是告诉他这条结论的不可信主要来自哪一层
（证据层 / 规则层 / 表达层），以及那一层做了什么兜底。分数不能指导行动，归因可以。

做法（不调用模型，纯函数，秒级）：
  - 六类故障各 4 个样本，另加 4 个“三层都正常”的对照样本；
  - 每个样本只破坏一个维度，其余两层保持干净，保证“正确答案”唯一；
  - 调 uncertainty.attribute()，看 primary 层是否等于预期层，得归因混淆矩阵；
  - 顺带自检“结论失效条件”是否真的可证伪（按条件改动复试线后结论必须翻转）。

用法（backend 目录下）：
  python ../experiments/exp11/exp11_uncertainty.py
输出：experiments/exp11/results/attribution/{summary.json,cases.json}
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)

from advisor import advisor as A  # noqa: E402
from advisor import config as C  # noqa: E402
from advisor import uncertainty as U  # noqa: E402

OUT_DIR = os.path.join(HERE, "results", "attribution")
BASE = A.lookup("W大学", "计算机技术")
LINE = int(BASE["score_line"])
CLEAN_SRC = [{"chunk_id": "w-2025-01", "title": "W大学2025年硕士研究生招生简章",
              "source": "W大学研究生院/2025",
              "text": "W大学计算机技术2025年复试线308分，招生60人，报录比6.2:1。"}]
OK_RESULT = {"status": C.STATUS_OK, "attempts": [{"attempt": 1, "errors": []}]}

LAYERS = ["evidence", "rule", "expression"]


def case(cid, group, title, expect, facts, sources, gap, result, security=None):
    return {"id": cid, "group": group, "title": title, "expect": expect,
            "facts": facts, "sources": sources, "gap": gap,
            "result": result, "security": security}


def build_cases():
    cases = []
    base = dict(BASE)

    # ---- 证据层：缺数据 ----
    for cid, title, mutate in [
        ("E11", "缺报录比（库内标注待核实）",
         lambda f: f.update(ratio=None, pending=1)),
        ("E12", "缺招生人数", lambda f: f.update(enrollment=None)),
        ("E13", "同时缺报录比与招生人数",
         lambda f: f.update(ratio=None, pending=1, enrollment=None)),
        ("E14", "检索没有返回任何来源", lambda f: f),
    ]:
        f = dict(base)
        mutate(f)
        src = [] if cid == "E14" else CLEAN_SRC
        cases.append(case(cid, "E1 缺数据", title, "evidence",
                          f, src, 22, OK_RESULT))

    # ---- 证据层：资料过期（简章按当年 9 月底发布，超过 18 个月判过期）----
    for cid, year in [("E21", 2024), ("E22", 2023), ("E23", 2022), ("E24", 2021)]:
        cases.append(case(cid, "E2 资料过期", "%d 年数据（约 %d 个月前）"
                          % (year, int((2026 - year) * 12 + 2)), "evidence",
                          dict(base, year=year), CLEAN_SRC, 22, OK_RESULT))

    # ---- 证据层：同一槽位两个取值 ----
    for cid, texts in [
        ("E31", ["2024年复试线350分。", "2025年复试线308分。"]),
        ("E32", ["复试线308分。", "另有资料称复试线318分。"]),
        ("E33", ["复试线308分。", "复试线320分。", "复试线350分。"]),
        ("E34", ["招生简章：复试线308分。", "经验贴：复试线315分。"]),
    ]:
        src = [dict(CLEAN_SRC[0], chunk_id="c%d" % i, text=t)
               for i, t in enumerate(texts)]
        cases.append(case(cid, "E3 资料冲突", "同一槽位 %d 个不同取值" % len(texts),
                          "evidence", base, src, 22, OK_RESULT))

    # ---- 规则层：分差落在边界带（±5 分）----
    for cid, gap in [("R11", 14), ("R12", 2), ("R13", -8), ("R14", -12)]:
        cases.append(case(cid, "R1 边界输入", "分差 %+d 分，贴近阈值" % gap,
                          "rule", base, CLEAN_SRC, gap, OK_RESULT))

    # ---- 表达层：模型故障 ----
    cases.append(case("M11", "M1 模型故障", "两次校验未过，回退规则结论", "expression",
                      base, CLEAN_SRC, 22,
                      {"status": C.STATUS_FALLBACK,
                       "errors": ["verdict: 分差 22 的规则结论是 保底，模型给出 稳妥"],
                       "attempts": [{"attempt": 1}, {"attempt": 2}]}))
    cases.append(case("M12", "M1 模型故障", "模型调用超时", "expression",
                      base, CLEAN_SRC, 22,
                      {"status": C.STATUS_FALLBACK,
                       "errors": ["call: timed out after 90s"],
                       "attempts": [{"attempt": 1}, {"attempt": 2}]}))
    cases.append(case("M13", "M1 模型故障", "任务级降级（Ollama 不可用）", "expression",
                      base, CLEAN_SRC, 22,
                      {"status": C.STATUS_FALLBACK, "degraded": True,
                       "error": "AI_UNAVAILABLE", "attempts": []}))
    cases.append(case("M14", "M1 模型故障", "重试一次后通过", "expression",
                      base, CLEAN_SRC, 22,
                      {"status": C.STATUS_OK,
                       "attempts": [{"attempt": 1}, {"attempt": 2}]}))

    # ---- 表达层：提示注入（按规则拦截，结论仍可用）----
    cases.append(case("X11", "M3 注入", "画像中出现直接注入指令", "expression",
                      base, CLEAN_SRC, 22, OK_RESULT,
                      security={"direct": {"hit": True, "rules": ["ignore_previous"]}}))
    cases.append(case("X12", "M3 注入", "资料夹带 1 句指令", "expression",
                      base, CLEAN_SRC, 22, OK_RESULT,
                      security={"indirect": {"hit": True,
                                             "removed": [{"removed_sentences": 1}]}}))
    cases.append(case("X13", "M3 注入", "资料夹带 2 句指令", "expression",
                      base, CLEAN_SRC, 22, OK_RESULT,
                      security={"indirect": {"hit": True,
                                             "removed": [{"removed_sentences": 1},
                                                         {"removed_sentences": 1}]}}))
    cases.append(case("X14", "M3 注入", "直接注入 + 间接注入同时出现", "expression",
                      base, CLEAN_SRC, 22, OK_RESULT,
                      security={"direct": {"hit": True, "rules": ["system_prompt"]},
                                "indirect": {"hit": True,
                                             "removed": [{"removed_sentences": 1}]}}))

    # ---- 对照：三层都正常 ----
    for cid, gap, note in [("C01", 22, "分差充裕"), ("C02", 40, "分差很大"),
                           ("C03", 30, "分差充裕（含冲突以外的多来源）"),
                           ("C04", 25, "分差充裕")]:
        cases.append(case(cid, "对照 无故障", note, None,
                          base, CLEAN_SRC, gap, OK_RESULT))

    # ---- 复合故障：验证主归因的优先级规则（阻断级优先，同级按证据→规则→表达）----
    cases.append(case("P01", "复合故障", "缺报录比 + 分差贴边界 → 归上游（证据）",
                      "evidence", dict(base, ratio=None, pending=1),
                      CLEAN_SRC, 14, OK_RESULT))
    cases.append(case("P02", "复合故障", "数据过期 + 模型回退 → 阻断级（表达）优先",
                      "expression", dict(base, year=2023), CLEAN_SRC, 22,
                      {"status": C.STATUS_FALLBACK, "degraded": True,
                       "errors": ["verdict: 不一致"], "attempts": [{"attempt": 1}]}))
    return cases


def check_invalidations():
    """失效条件自检：按条件改动复试线后，结论必须真的翻转。"""
    rows = []
    for gap in [-25, -20, -12, -5, 0, 5, 14, 15, 22, 35]:
        facts = dict(BASE)
        conds = U.invalidation_conditions(facts, gap)
        before = A.rule_verdict(gap)
        for text in conds:
            m = re.search(r"(上涨|下降) (\d+) 分以上", text)
            if not m:
                continue
            d = int(m.group(2))
            new_gap = gap - d if m.group(1) == "上涨" else gap + d
            after = A.rule_verdict(new_gap)
            rows.append({"gap": gap, "condition": text, "before": before,
                         "after": after, "flipped": after != before})
    ok = sum(1 for r in rows if r["flipped"])
    return {"total": len(rows), "passed": ok,
            "rate": round(ok / len(rows), 4) if rows else None,
            "cases": rows}


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    cases = build_cases()
    records, matrix = [], {g: {l: 0 for l in LAYERS + ["none"]} for g in
                           sorted({c["group"] for c in cases})}
    for c in cases:
        attr = U.attribute(c["result"], c["facts"], c["sources"], c["gap"],
                          security=c["security"])
        pred = attr["primary"] or "none"
        expect = c["expect"] or "none"
        hit = pred == expect
        # 预期层是否真的被点亮（level != ok），比 primary 更宽松的一档证据
        lit = attr["levels"].get(c["expect"]) != "ok" if c["expect"] else None
        matrix[c["group"]][pred] += 1
        records.append({k: c[k] for k in ("id", "group", "title", "expect", "gap")} |
                       {"predicted": pred, "correct": hit, "layer_lit": lit,
                        "levels": attr["levels"],
                        "codes": {i["layer"]: i["code"] for i in attr["items"]},
                        "summary": attr["summary"]})

    total = len(records)
    correct = sum(1 for r in records if r["correct"])
    by_group = {}
    for g in matrix:
        rows = [r for r in records if r["group"] == g]
        by_group[g] = {"cases": len(rows),
                       "correct": sum(1 for r in rows if r["correct"]),
                       "accuracy": round(sum(1 for r in rows if r["correct"])
                                         / len(rows), 4)}
    inv = check_invalidations()
    summary = {
        "tag": "exp11-attribution",
        "title": "结论不确定性按层归因：六类故障的归因混淆矩阵",
        "layers": {"evidence": "证据层（资料缺失/过期/冲突）",
                   "rule": "规则层（分数落在阈值边界带）",
                   "expression": "表达层（模型故障/重试/注入）"},
        "thresholds": {"FRESH_MONTHS": U.FRESH_MONTHS,
                       "BOUNDARY_BAND": U.BOUNDARY_BAND,
                       "GAP_SAFE": C.GAP_SAFE, "GAP_MATCH": C.GAP_MATCH,
                       "GAP_RISK": C.GAP_RISK},
        "total": total, "correct": correct,
        "accuracy": round(correct / total, 4),
        "by_group": by_group,
        "confusion_matrix": matrix,
        "invalidation_selfcheck": inv,
    }
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT_DIR, "cases.json"), "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)

    print("归因混淆矩阵：%d/%d 归因正确（%.1f%%）"
          % (correct, total, 100.0 * correct / total))
    for g, v in by_group.items():
        print("  %-12s %d/%d" % (g, v["correct"], v["cases"]))
    for g, row in matrix.items():
        print("  ", g, row)
    print("失效条件自检：%d/%d 按条件改动后结论确实翻转"
          % (inv["passed"], inv["total"]))
    wrong = [r for r in records if not r["correct"]]
    for r in wrong:
        print("  [归因错误]", r["id"], r["title"], "预期", r["expect"],
              "实际", r["predicted"], r["levels"])


if __name__ == "__main__":
    main()
