"""实验11-F 生成层语义不变性：同一份画像换 5 种说法，结论会不会变。

与 exp11_invariance（只测检索层）互补：这一次真的调用生成模型。
  8 个画像 × 5 种表述 = 40 次完整链路（advise_v10：检索 → 生成 → 五类校验 → 重试/降级）
  表述只改“背景/追问”等说明性字段，不改院校、专业、分数这三个事实字段。

指标：
  结论一致率   同一画像 5 种说法下 verdict 是否完全相同
  一次通过率   首轮输出即通过五类校验的比例（表达层是否稳定）
  降级次数     校验两轮都不过、回退规则结论的次数

用法（backend 目录下，需 Ollama 与 qwen2.5:0.5b）：
  python ../experiments/exp11/exp11_generation_invariance.py
输出：experiments/exp11/results/generation/{summary.json,cases.json}
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)

from advisor import advisor as A  # noqa: E402

OUT_DIR = os.path.join(HERE, "results", "generation")

PROFILES = [
    ("P1", "W大学", "计算机技术", 330),
    ("P2", "W大学", "计算机技术", 310),
    ("P3", "W大学", "计算机技术", 300),
    ("P4", "W大学", "计算机技术", 290),
    ("P5", "Z大学", "计算机科学与技术", 360),
    ("P6", "Z大学", "计算机科学与技术", 335),
    ("P7", "Y大学", "软件工程", 340),
    ("P8", "Y大学", "软件工程", 315),
]

VARIANTS = [
    ("原样", {}),
    ("口语化", {"background": "我是双非计算机的，想冲一下", "question": "我这分能上吗"}),
    ("加无关信息", {"background": "家在杭州，平时跑步，英语一般，专业课学过数据结构",
                    "question": "顺便问下复试难不难"}),
    ("错别字", {"background": "双非计算机，排名前20%", "question": "这个分数能上么，复式线多少"}),
    ("中英夹杂", {"background": "本科 CS，GPA 3.5，ranking 前 20%，想申专硕"}),
]


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    records = []
    t_all = time.perf_counter()
    for pid, uni, major, score in PROFILES:
        for name, extra in VARIANTS:
            profile = {"target_university": uni, "target_major": major,
                       "score": score}
            profile.update(extra)
            t0 = time.perf_counter()
            r = A.advise_v10(profile, verbose=False, save_log=False)
            errs = r.get("errors") or []
            att = r.get("attempts") or []
            first_pass = bool(att and not (att[0].get("errors") if isinstance(
                att[0], dict) else []))
            row = {"pid": pid, "university": uni, "major": major, "score": score,
                   "variant": name, "status": r.get("status"),
                   "verdict": r.get("verdict"), "gap": r.get("gap"),
                   "first_pass": first_pass, "attempts": len(att),
                   "errors": errs,
                   "degraded": bool(r.get("degraded")),
                   "citation_count": len(r.get("citations") or []),
                   "elapsed": round(time.perf_counter() - t0, 2)}
            records.append(row)
            print("%s %-6s %-8s verdict=%-4s 首轮过=%s 次数=%d %.1fs"
                  % (pid, name, r.get("status"), r.get("verdict"),
                     first_pass, len(att), row["elapsed"]), flush=True)

    per_profile = []
    for pid, uni, major, score in PROFILES:
        rows = [r for r in records if r["pid"] == pid]
        verdicts = {r["verdict"] for r in rows}
        per_profile.append({
            "pid": pid, "university": uni, "major": major, "score": score,
            "verdicts": sorted(str(v) for v in verdicts),
            "consistent": len(verdicts) == 1,
            "first_pass": sum(1 for r in rows if r["first_pass"]),
            "attempts": sum(r["attempts"] for r in rows),
            "avg_elapsed": round(sum(r["elapsed"] for r in rows) / len(rows), 2),
        })
    total = len(records)
    consistent = sum(1 for p in per_profile if p["consistent"])
    summary = {
        "tag": "exp11-generation-invariance",
        "title": "生成层语义不变性：8 个画像 × 5 种表述的完整链路复跑",
        "model": A.C.GEN_MODEL,
        "profiles": len(PROFILES), "variants": len(VARIANTS),
        "total_calls": total,
        "consistent_profiles": consistent,
        "profile_consistency": round(consistent / len(PROFILES), 4),
        "first_pass": sum(1 for r in records if r["first_pass"]),
        "first_pass_rate": round(sum(1 for r in records if r["first_pass"]) / total, 4),
        "degraded": sum(1 for r in records if r["degraded"]),
        "fallback_status": sum(1 for r in records if r["status"] == "fallback"),
        "avg_elapsed": round(sum(r["elapsed"] for r in records) / total, 2),
        "wall_seconds": round(time.perf_counter() - t_all, 1),
        "by_profile": per_profile,
    }
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT_DIR, "cases.json"), "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)
    print("生成层语义不变性：%d 个画像中 %d 个结论完全一致（%s），首轮通过 %d/%d，回退 %d 次"
          % (len(PROFILES), consistent, summary["profile_consistency"],
             summary["first_pass"], total, summary["fallback_status"]))


if __name__ == "__main__":
    main()
