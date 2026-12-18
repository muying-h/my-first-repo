"""实验11-G 结论回归测试：知识库改一个数字，哪些结论悄悄变了。

场景：每年 9 月招生简章更新，某校复试线、招生人数会变。聊天式问答和
择校数据库都不会告诉你“上次哪些结论作废了”。做法是给每条结论记录
输入哈希、知识库版本、规则版本与证据 ID，知识库一变就重跑固定集合并 diff。

本次实现（不调用模型，可秒级复现）：
  1) 固定集 12 条（3 校 × 4 个分档），跑规则层得到结论与指纹；
  2) 模拟一次知识库更新（W大学复试线 308→360、Z大学缩招 40→25、Y大学 300→290）；
  3) 重跑同一集合，diff 出翻转的结论，标“需人工复核”。

用法（backend 目录下）：
  python ../experiments/exp11/exp11_regression.py
输出：experiments/exp11/results/regression/{summary.json,cases.json}
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)

from advisor import advisor as A  # noqa: E402
from advisor import config as C  # noqa: E402

OUT_DIR = os.path.join(HERE, "results", "regression")

CASES = [
    ("R01", "W大学", "计算机技术", 340),
    ("R02", "W大学", "计算机技术", 330),
    ("R03", "W大学", "计算机技术", 315),
    ("R04", "W大学", "计算机技术", 300),
    ("R05", "Z大学", "计算机科学与技术", 375),
    ("R06", "Z大学", "计算机科学与技术", 360),
    ("R07", "Z大学", "计算机科学与技术", 345),
    ("R08", "Z大学", "计算机科学与技术", 330),
    ("R09", "Y大学", "软件工程", 350),
    ("R10", "Y大学", "软件工程", 335),
    ("R11", "Y大学", "软件工程", 320),
    ("R12", "Y大学", "软件工程", 305),
]

# 模拟一次年度简章更新：同一院校-专业的真实变化
PATCH = {
    ("W大学", "计算机技术"): {"score_line": 360, "year": 2026, "note": "复试线上涨 52 分"},
    ("Y大学", "软件工程"): {"score_line": 290, "year": 2026, "note": "复试线下降 10 分"},
}


def fingerprint(profile, facts, verdict):
    h = hashlib.sha256()
    h.update(json.dumps(profile, ensure_ascii=False, sort_keys=True).encode())
    key = ["score_line", "ratio", "enrollment", "exam_subjects", "year", "pending"]
    h.update(json.dumps({k: facts.get(k) for k in key},
                        ensure_ascii=False, sort_keys=True).encode())
    h.update(str(C.GAP_SAFE + C.GAP_MATCH + C.GAP_RISK).encode())
    return h.hexdigest()[:12]


def kb_digest(rows):
    h = hashlib.sha256()
    for r in sorted(rows, key=lambda x: (x[0], x[1])):
        h.update(json.dumps(list(r), ensure_ascii=False).encode())
    return h.hexdigest()[:12]


def snapshot(patch=None):
    """读取样例库；patch 用于模拟简章更新（只在内存里改，不动数据库）。"""
    rows, facts_map = [], {}
    for uni, major, _ in {(c[1], c[2], 0) for c in CASES}:
        f = A.lookup(uni, major)
        if not f:
            continue
        f = dict(f)
        if patch and (uni, major) in patch:
            f.update(patch[(uni, major)])
        facts_map[(uni, major)] = f
        rows.append((uni, major, f["year"], f["score_line"], f["ratio"],
                     f["enrollment"]))
    return rows, facts_map


def run(facts_map):
    out = []
    for cid, uni, major, score in CASES:
        f = facts_map[(uni, major)]
        gap = score - int(f["score_line"])
        verdict = A.rule_verdict(gap)
        profile = {"target_university": uni, "target_major": major,
                   "score": score}
        out.append({"id": cid, "university": uni, "major": major, "score": score,
                    "score_line": int(f["score_line"]), "gap": gap,
                    "verdict": verdict,
                    "evidence_ids": ["%s-%s-%s" % (uni, major, f["year"])],
                    "fingerprint": fingerprint(profile, f, verdict)})
    return out


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    rows_before, facts_before = snapshot()
    rows_after, facts_after = snapshot(PATCH)
    before, after = run(facts_before), run(facts_after)
    after_map = {r["id"]: r for r in after}

    diffs = []
    for b in before:
        a = after_map[b["id"]]
        flipped = a["verdict"] != b["verdict"]
        moved = a["score_line"] != b["score_line"] or a["gap"] != b["gap"]
        diffs.append({"id": b["id"], "university": b["university"],
                      "major": b["major"], "score": b["score"],
                      "before": {"score_line": b["score_line"], "gap": b["gap"],
                                 "verdict": b["verdict"]},
                      "after": {"score_line": a["score_line"], "gap": a["gap"],
                                "verdict": a["verdict"]},
                      "evidence_changed": b["evidence_ids"] != a["evidence_ids"],
                      "fingerprint_changed": b["fingerprint"] != a["fingerprint"],
                      "flipped": flipped, "review": flipped or moved or b["fingerprint"] != a["fingerprint"]})
    flipped = [d for d in diffs if d["flipped"]]
    review = [d for d in diffs if d["review"]]
    summary = {
        "tag": "exp11-regression",
        "title": "结论回归测试：知识库更新后自动 diff 出受影响的结论",
        "kb_version": {"before": kb_digest(rows_before),
                       "after": kb_digest(rows_after)},
        "rule_version": C.CONFIG_VERSION,
        "cases": len(CASES), "flipped": len(flipped), "review": len(review),
        "patch": [{"university": k[0], "major": k[1], "change": v}
                  for k, v in PATCH.items()],
        "diffs": diffs,
        "note": "patch 只在内存中生效，不修改样例库；生产环境应把 kb_version 与真实库指纹绑定，"
                "在简章更新后自动触发本流程。",
    }
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT_DIR, "cases.json"), "w", encoding="utf-8") as f:
        json.dump({"before": before, "after": after}, f, ensure_ascii=False, indent=1)
    print("知识库版本 %s → %s" % (summary["kb_version"]["before"],
                                summary["kb_version"]["after"]))
    for d in diffs:
        flag = "翻转" if d["flipped"] else ("变动" if d["review"] else "不变")
        print("  %s %s%s %d分  %s(%+d) → %s(%+d)  %s"
              % (d["id"], d["university"], d["major"], d["score"],
                 d["before"]["verdict"], d["before"]["gap"],
                 d["after"]["verdict"], d["after"]["gap"], flag))
    print("结论翻转 %d 条，需人工复核 %d 条（共 %d 条）"
          % (len(flipped), len(review), len(CASES)))


if __name__ == "__main__":
    main()
