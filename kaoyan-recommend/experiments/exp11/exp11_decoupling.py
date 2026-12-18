"""实验11-D 表达质量与判断质量解耦：一张 2×2 图。

数据全部来自已有运行日志（不重新调模型）：
  backend/rag/run_log/eval_v10_1110_090659.json   qwen2.5:1.5b，四套方案同集对比
  backend/rag/run_log/eval_v10_1113_102157.json   qwen2.5:0.5b，四套方案同集对比
横轴：引用可追溯率（正文/字段里能对上来源的比例）= 表达质量的可核查部分
纵轴：结论正确率
读法：点落在右上角才算“又可信又能看”；右下角是“说得漂亮但结论会漂”。

用法（backend 目录下）：
  python ../experiments/exp11/exp11_decoupling.py
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)

OUT_DIR = os.path.join(HERE, "results", "decoupling")
# 交付物目录：软件应用开发实际/最终提交/图表（在仓库之外，供文档与 PPT 引用）
FIG_DIR = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "最终提交", "图表"))
RUN_LOG = os.path.join(BACKEND, "rag", "run_log")

LABELS = {"rule": "纯规则（无 AI）", "direct": "纯模型（不检索）",
          "v09": "检索 + 自由文本（V0.9）", "v10": "三层完整（V1.0）"}
TAGS = {"rule": "B0", "direct": "B1", "v09": "V0.9", "v10": "V1.0"}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def pick_logs():
    """取每个模型最新一次四套方案齐全的评测日志。"""
    best = {}
    for p in glob.glob(os.path.join(RUN_LOG, "eval_v10_*.json")):
        d = load(p)
        if len(d.get("systems") or {}) < 4:
            continue
        model = d.get("model", "?")
        if model not in best or d.get("created", "") > best[model].get("created", ""):
            best[model] = d
    return best


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    logs = pick_logs()
    points = []
    for model, d in sorted(logs.items()):
        for key in ("rule", "direct", "v09", "v10"):
            s = (d.get("systems") or {}).get(key)
            if not s:
                continue
            if key == "rule" and model != sorted(logs)[-1]:
                continue  # 纯规则与模型无关，只画一个点，避免重合
            points.append({
                "model": model, "system": key, "tag": TAGS[key],
                "label": ("纯规则（无 AI）" if key == "rule" else
                          "%s · %s" % (LABELS[key], model.replace("qwen2.5:", ""))),
                "accuracy": s.get("accuracy"),
                "citation_rate": s.get("citation_rate"),
                "structured_rate": s.get("structured_rate"),
                "fabrication_rate": s.get("fabrication_rate"),
                "source_log": os.path.basename(d.get("_path", "")),
                "created": d.get("created"),
            })
    out = {"tag": "exp11-decoupling",
           "title": "表达质量（引用可追溯率）与判断质量（结论正确率）的解耦",
           "note": "数据取自实验7/9 四套方案同集评测日志，未重新调用模型",
           "x": "引用可追溯率（%）", "y": "结论正确率（%）",
           "models": sorted(logs),
           "points": points}
    path = os.path.join(OUT_DIR, "matrix.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    try:
        draw(out)
    except Exception as exc:
        print("[绘图跳过] %s" % exc)
    for p in points:
        print("%-28s 正确率 %5s  引用率 %5s  结构化 %5s"
              % (p["label"], p["accuracy"], p["citation_rate"],
                 p["structured_rate"]))


def draw(out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
    plt.rcParams["axes.unicode_minus"] = False
    fig, ax = plt.subplots(figsize=(7.6, 5.4), dpi=200)
    ax.axvspan(50, 105, color="#F4F1EA", zorder=0)
    ax.axhline(50, color="#D8D2C4", lw=0.9, zorder=1)
    ax.axvline(50, color="#D8D2C4", lw=0.9, zorder=1)
    style = {"rule": ("#0F3D3E", "s"), "v10": ("#0F3D3E", "o"),
             "v09": ("#B4451F", "^"), "direct": ("#8A8A8A", "x")}
    # (方案, 模型) -> 标签相对偏移，逐个手排避免重叠/出界
    offsets = {("rule", "1.5b"): (10, 4),
               ("direct", "1.5b"): (10, 2), ("direct", "0.5b"): (10, 2),
               ("v09", "1.5b"): (12, 4), ("v09", "0.5b"): (12, -16),
               ("v10", "1.5b"): (-10, 16), ("v10", "0.5b"): (-12, 14)}
    for p in out["points"]:
        c, m = style[p["system"]]
        filled = p["system"] == "v10"
        ax.scatter(p["citation_rate"], p["accuracy"], s=115, marker=m,
                   color=c, zorder=3, alpha=0.95 if filled else 0.75,
                   edgecolors="white" if m != "x" else None, linewidths=1.2)
        suffix = p["model"].split(":")[-1]
        dx, dy = offsets.get((p["system"], suffix), (10, 6))
        ax.annotate(p["label"], (p["citation_rate"], p["accuracy"]),
                    textcoords="offset points", xytext=(dx, dy),
                    fontsize=8.8, color="#333",
                    ha="right" if dx < 0 else "left")
    ax.set_xlim(-8, 116)
    ax.set_ylim(-10, 112)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel(out["x"], fontsize=10)
    ax.set_ylabel(out["y"], fontsize=10)
    ax.set_title("引用规范 ≠ 结论可靠：协议把模型能力与判断质量解耦", fontsize=12)
    ax.text(112, 12, "表达可核查\n结论会漂", fontsize=9, color="#B4451F",
            ha="right", va="bottom")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    p1 = os.path.join(OUT_DIR, "decoupling.png")
    fig.savefig(p1, bbox_inches="tight")
    plt.close(fig)
    os.makedirs(FIG_DIR, exist_ok=True)
    import shutil
    shutil.copyfile(p1, os.path.join(FIG_DIR, "图F-12_解耦矩阵.png"))
    print("图已写入", p1)


if __name__ == "__main__":
    main()
