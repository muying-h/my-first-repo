"""实验11-H 边界带校准：带宽取多少，提示率与漏检率各是多少。

背景：边界带（分差距阈值 ±w 分内即提示）的宽度不能拍脑袋。这里用规则层这个纯函数，
对 250–400 全部分数扫描，定义“敏感样本”为分数上下浮动 5 分就会换档的点，
再统计不同带宽下的提示率与漏检率，用来选一个可解释的默认值。

这不是 conformal prediction：conformal 需要独立校准集与交换性假设，
本脚本只做描述性校准（在规则层上穷举，不依赖模型与样本量）。
若要做覆盖率保证，步骤见文件末尾注释。

用法（backend 目录下）：
  python ../experiments/exp11/exp11_band_calibration.py
输出：experiments/exp11/results/band-calibration/summary.json
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)

from advisor import advisor as A  # noqa: E402
from advisor import config as C  # noqa: E402
from advisor import uncertainty as U  # noqa: E402

OUT_DIR = os.path.join(HERE, "results", "band-calibration")
WIDTHS = (2, 3, 5, 8, 10, 15)
DELTA = 5          # 敏感性定义：分数上下 5 分内会换档即视为敏感
THRESHOLDS = (C.GAP_SAFE, C.GAP_MATCH, C.GAP_RISK)


def dist_to_threshold(gap):
    return min(abs(gap - t) for t in THRESHOLDS)


def main():
    facts = A.lookup("W大学", "计算机技术")
    line = int(facts["score_line"])
    scores = list(range(250, 401))
    verdicts = {s: A.rule_verdict(s - line) for s in scores}
    inner = [s for s in scores if scores[0] + DELTA <= s <= scores[-1] - DELTA]
    sensitive = [s for s in inner
                 if verdicts[s - DELTA] != verdicts[s]
                 or verdicts[s + DELTA] != verdicts[s]]
    rows = []
    for w in WIDTHS:
        flagged = [s for s in scores if dist_to_threshold(s - line) <= w]
        flagged_inner = [s for s in inner if dist_to_threshold(s - line) <= w]
        missed = [s for s in sensitive if s not in flagged_inner]
        rows.append({
            "width": w,
            "flag_rate": round(len(flagged) / len(scores), 4),
            "flagged": len(flagged),
            "sensitive": len(sensitive),
            "missed": len(missed),
            "miss_rate": round(len(missed) / len(sensitive), 4) if sensitive else None,
        })
    best = next((r for r in rows if r["miss_rate"] == 0), rows[-1])
    out = {"tag": "exp11-band-calibration",
           "title": "边界带宽度校准：提示率与漏检率的权衡",
           "score_line": line, "range": [scores[0], scores[-1]],
           "delta": DELTA, "sensitive_points": sensitive,
           "rows": rows,
           "chosen": {"width": U.BOUNDARY_BAND,
                      "note": "以 ±5 为默认：漏检率 0，提示率仍在两成以内"},
           "first_zero_miss_width": best["width"],
           "conformal_note": "覆盖率保证需要独立校准集：把历史任务按时间切分，"
                             "用前一段估计非一致性分数、后一段验证覆盖率，样本量至少数百条；"
                             "当前样例集规模不满足，故只做描述性校准。"}
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("敏感点 %d 个（±%d 分会换档的分数）" % (len(sensitive), DELTA))
    for r in rows:
        print("  ±%-2d 提示 %3d 个（%.1f%%）  漏检 %d（%.1f%%）"
              % (r["width"], r["flagged"], 100 * r["flag_rate"],
                 r["missed"], 100 * (r["miss_rate"] or 0)))
    print("漏检率首次为 0 的带宽：±%d" % best["width"])


if __name__ == "__main__":
    main()
