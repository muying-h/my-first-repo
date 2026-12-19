"""实验13-B 规则层性质测试：不用样例，穷举输入空间。

对 3 所样例院校、250–400 每一分（共 453 个点）全量求值，验证三条性质：
  P1 单调性：分数上升时结论的安全等级不下降（不建议<冲刺<稳妥<保底）；
  P2 互斥完备：任何（院校，分数）恰好落入四类之一；
  P3 跨校可比：同一分数下，复试线更高的学校，其安全等级不高于复试线更低的学校。

用法（backend 目录）：
  python ../experiments/exp13/exp13_rule_properties.py
输出：experiments/exp13/results/rule-properties/summary.json
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)

from advisor import advisor as A  # noqa: E402
from advisor import config as C  # noqa: E402

OUT_DIR = os.path.join(HERE, "results", "rule-properties")
RANK = {"不建议": 0, "冲刺": 1, "稳妥": 2, "保底": 3}
SCHOOLS = (("W大学", "计算机技术"), ("Z大学", "计算机科学与技术"),
           ("Y大学", "软件工程"))
SCORES = range(250, 401)


def main():
    facts = {}
    for uni, major in SCHOOLS:
        f = A.lookup(uni, major)
        if not f:
            raise SystemExit("样例库缺少 %s%s，请先运行建库脚本" % (uni, major))
        facts[uni] = f

    table = {}
    for uni, f in facts.items():
        line = int(f["score_line"])
        table[uni] = {s: A.rule_verdict(s - line) for s in SCORES}

    # P1 单调性
    p1_bad = []
    for uni, row in table.items():
        prev = None
        for s in SCORES:
            r = RANK[row[s]]
            if prev is not None and r < prev:
                p1_bad.append({"university": uni, "score": s,
                               "from": row[s - 1], "to": row[s]})
            prev = r

    # P2 互斥完备
    p2_bad = []
    for uni, row in table.items():
        for s in SCORES:
            if sum(row[s] == v for v in C.VERDICTS) != 1:
                p2_bad.append({"university": uni, "score": s})

    # P3 跨校可比
    p3_bad, p3_checked = [], 0
    order = sorted(facts, key=lambda u: int(facts[u]["score_line"]))
    for i, lo in enumerate(order):
        for hi in order[i + 1:]:
            for s in SCORES:
                p3_checked += 1
                if RANK[table[lo][s]] < RANK[table[hi][s]]:
                    p3_bad.append({"lower_line": lo, "higher_line": hi, "score": s})

    total = len(facts) * len(SCORES)
    out = {
        "tag": "exp13-rule-properties",
        "title": "规则层性质测试（穷举）",
        "schools": {u: {"score_line": int(f["score_line"])} for u, f in facts.items()},
        "points": total,
        "P1_monotonic": {"checked": total, "violations": len(p1_bad),
                         "detail": p1_bad[:5]},
        "P2_exhaustive": {"checked": total, "violations": len(p2_bad),
                          "detail": p2_bad[:5]},
        "P3_cross_school": {"checked": p3_checked, "violations": len(p3_bad),
                            "detail": p3_bad[:5]},
        "pass": not (p1_bad or p2_bad or p3_bad),
        "conclusion": "规则层是纯函数，因此可以对全部输入空间穷举，而不是用少量样例“看起来对”。",
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as fp:
        json.dump(out, fp, ensure_ascii=False, indent=1)
    print("采样点 %d（%d 校 × %d 分）" % (total, len(facts), len(SCORES)))
    print("P1 单调性   违例 %d" % len(p1_bad))
    print("P2 互斥完备 违例 %d" % len(p2_bad))
    print("P3 跨校可比 违例 %d（比较 %d 次）" % (len(p3_bad), p3_checked))
    print("总判定：%s" % ("通过" if out["pass"] else "未通过"))


if __name__ == "__main__":
    main()
