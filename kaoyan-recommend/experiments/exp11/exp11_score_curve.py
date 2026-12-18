"""实验11-C 分数—结论曲线与反事实：把二值判断变成连续信息。

规则层是纯函数（score_line 与阈值为常量），因此可以对分数做全量扫描：
同一所学校，分数从 250 到 400，结论如何从“不建议”走到“保底”，边界落在哪一分。

产出：
  results/score-curve/curve.json   分段、边界分、示例反事实
  results/score-curve/curve.png    带状图（同时复制到 最终提交/图表/）

用法（backend 目录下）：
  python ../experiments/exp11/exp11_score_curve.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)

from advisor import advisor as A  # noqa: E402
from advisor import config as C  # noqa: E402

OUT_DIR = os.path.join(HERE, "results", "score-curve")
# 交付物目录：软件应用开发实际/最终提交/图表（在仓库之外，供文档与 PPT 引用）
FIG_DIR = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "最终提交", "图表"))
COLORS = {"保底": "#0F3D3E", "稳妥": "#3F7A6B", "冲刺": "#B4451F", "不建议": "#8A8A8A"}


def main():
    facts = A.lookup("W大学", "计算机技术")
    line = int(facts["score_line"])
    scores = list(range(250, 401))
    points = [{"score": s, "gap": s - line, "verdict": A.rule_verdict(s - line)}
              for s in scores]

    bands, cur = [], None
    for p in points:
        if cur is None or p["verdict"] != cur["verdict"]:
            cur = {"verdict": p["verdict"], "from": p["score"], "to": p["score"],
                   "count": 1}
            bands.append(cur)
        else:
            cur["to"] = p["score"]
            cur["count"] += 1

    # 边界分：结论切换处的分数
    boundaries = [{"at": b["from"], "from": bands[i - 1]["verdict"],
                   "to": b["verdict"]} for i, b in enumerate(bands) if i]

    def counterfactual(score):
        """给定分数，给出“升一档要多少分”“掉一档要丢多少分”的反事实。"""
        gap = score - line
        v = A.rule_verdict(gap)
        order = [("不建议", None), ("冲刺", C.GAP_RISK),
                 ("稳妥", C.GAP_MATCH), ("保底", C.GAP_SAFE)]
        idx = [o[0] for o in order].index(v)
        up = {}
        if idx < 3:
            tier, thr = order[idx + 1]
            need = line + thr
            up[tier] = {"score": need, "delta": max(need - score, 1)}
        down = {}
        if idx > 0:
            tier = order[idx - 1][0]
            start = line + order[idx][1]
            down[tier] = {"score": start - 1, "delta": score - start + 1}
        return {"score": score, "gap": gap, "verdict": v,
                "to_next": up, "to_drop": down,
                "distance_to_line": gap,
                "distance_to_safe": score - (line + C.GAP_SAFE)}

    demo = [counterfactual(s) for s in (290, 300, 305, 315, 322, 330, 345)]
    out = {"tag": "exp11-score-curve",
           "title": "W大学计算机技术：分数—结论曲线（规则层纯函数扫描）",
           "university": facts["university"], "major": facts["major"],
           "year": facts["year"], "score_line": line,
           "thresholds": {"GAP_SAFE": C.GAP_SAFE, "GAP_MATCH": C.GAP_MATCH,
                          "GAP_RISK": C.GAP_RISK},
           "range": {"from": scores[0], "to": scores[-1]},
           "bands": bands, "boundaries": boundaries,
           "counterfactual": demo,
           "points": points}
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "curve.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    try:
        draw(out)
    except Exception as exc:  # 绘图失败不影响数据落盘
        print("[绘图跳过] %s" % exc)
    print("分数—结论曲线：%d 分段，边界分 %s"
          % (len(bands), [b["at"] for b in boundaries]))
    for b in bands:
        print("  %-4s %d~%d" % (b["verdict"], b["from"], b["to"]))


def draw(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
    plt.rcParams["axes.unicode_minus"] = False
    fig, ax = plt.subplots(figsize=(9.2, 3.4), dpi=200)
    bands = out["bands"]
    line = out["score_line"]
    for b in bands:
        x0, w = b["from"] - 0.5, b["count"]
        ax.add_patch(Rectangle((x0, 0.18), w, 0.34, color=COLORS[b["verdict"]],
                               alpha=0.88, linewidth=0))
        ax.text(x0 + w / 2, 0.35, b["verdict"], color="white", fontsize=13,
                ha="center", va="center", fontweight="bold")
    ax.axvline(line, color="#B4451F", linestyle="--", linewidth=1.2)
    ax.text(line + 1.5, 0.56, "复试线 %d 分" % line, color="#B4451F", fontsize=9.5,
            ha="left", va="center")
    heights = [0.84, 1.04, 0.84]
    for i, bd in enumerate(out["boundaries"]):
        ax.annotate("%d 分 %s→%s" % (bd["at"], bd["from"], bd["to"]),
                    xy=(bd["at"], 0.55), xytext=(bd["at"], heights[i % 3]),
                    fontsize=8.5, color="#333", ha="center",
                    arrowprops=dict(arrowstyle="-", color="#999", lw=0.8))
    for s in (290, 330):
        cf = next(c for c in out["counterfactual"] if c["score"] == s)
        ax.plot([s], [0.15], marker="v", color="#1a1a1a", markersize=6)
        ax.text(s, 0.06, "%d 分 %s" % (s, cf["verdict"]), fontsize=9,
                ha="center", color="#1a1a1a")
    ax.set_xlim(out["range"]["from"] - 1, out["range"]["to"] + 1)
    ax.set_ylim(0, 1.14)
    ax.set_yticks([])
    ax.set_xlabel("初试预估分（分）", fontsize=10)
    ax.set_title("%s%s：同一所学校、同一套规则，分数连续变化时的结论分段"
                 % (out["university"], out["major"]), fontsize=12)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    p1 = os.path.join(OUT_DIR, "curve.png")
    fig.savefig(p1, bbox_inches="tight")
    plt.close(fig)
    os.makedirs(FIG_DIR, exist_ok=True)
    import shutil
    shutil.copyfile(p1, os.path.join(FIG_DIR, "图F-11_分数结论曲线.png"))
    print("图已写入", p1)


if __name__ == "__main__":
    main()
