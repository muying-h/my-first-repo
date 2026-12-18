"""实验11-E 检索层的语义不变性：同一问题换 5 种说法，检索是否还取到同一份资料。

动机：聊天式 AI 的结论会随措辞漂移；本系统把“取哪几段资料”交给检索，
只要检索对表述不敏感，结论就有了可复现的底座（生成层的一致性由实验9 稳定性数据支撑）。

做法（只调用本地嵌入模型 nomic-embed-text，不调用生成模型）：
  8 个基准问题 × 5 种改写（口语化 / 加无关信息 / 错别字 / 换语序 / 中英夹杂）= 40 次检索
指标：
  可用率      改写后仍判为“资料充足”的比例
  取件一致率  改写后 Top1 片段与基准问题完全相同的比例
  院校命中率  Top1 片段仍指向同一所院校的比例

用法（backend 目录下，需 Ollama 已启动且具备 nomic-embed-text）：
  python ../experiments/exp11/exp11_invariance.py
输出：experiments/exp11/results/invariance/{summary.json,cases.json}
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)

from rag.search import search  # noqa: E402

OUT_DIR = os.path.join(HERE, "results", "invariance")

BASES = [
    ("Q1", "Z大学", "Z大学计算机科学与技术 复试线 报录比 招生人数"),
    ("Q2", "Z大学", "Z大学计算机科学与技术 考试科目 学硕 专硕"),
    ("Q3", "Y大学", "Y大学软件工程 复试线 招生人数"),
    ("Q4", "Y大学", "Y大学软件工程 学费 学制"),
    ("Q5", "W大学", "W大学计算机技术 复试线 报录比"),
    ("Q6", "W大学", "W大学计算机技术 招生人数 考试科目"),
    ("Q7", "W大学", "W大学 复试比例 差额复试"),
    ("Q8", "Z大学", "Z大学计算机 竞争 好考吗 调剂"),
]

# (改写类型, 改写函数)：模拟真实用户的五种问法
VARIANTS = [
    ("原样", lambda q: q),
    ("口语化", lambda q: "我想问问，" + q.replace(" ", "") + "怎么样呀"),
    ("加无关信息", lambda q: q + "，我本科在杭州，平时喜欢跑步，想考个研"),
    ("错别字", lambda q: q.replace("复试线", "复式线").replace("招生", "招升")),
    ("换语序", lambda q: " ".join(reversed(q.split(" ")))),
    ("中英夹杂", lambda q: q.replace("复试线", "复试线 score line")
                             .replace("招生人数", "招生人数 enrollment")),
]


def top1(res):
    rs = res.get("results") or []
    return rs[0] if rs else None


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    records, base_info = [], {}
    for qid, school, q in BASES:
        r = search(q, k=3)
        t = top1(r)
        base_info[qid] = {"question": q, "school": school,
                          "ok": bool(r.get("ok") and r.get("sufficient")),
                          "top1": (t or {}).get("chunk_id"),
                          "top1_title": (t or {}).get("title"),
                          "error": r.get("error")}
        if not base_info[qid]["ok"]:
            print("[基准不可用]", qid, base_info[qid]["error"])
    by_type = {}
    for qid, school, q in BASES:
        for name, fn in VARIANTS:
            text = fn(q)
            r = search(text, k=3)
            t = top1(r)
            ok = bool(r.get("ok") and r.get("sufficient"))
            row = {"qid": qid, "school": school, "variant": name,
                   "question": text, "ok": ok,
                   "top1": (t or {}).get("chunk_id"),
                   "top1_title": (t or {}).get("title"),
                   "same_chunk": bool(t and base_info[qid]["top1"]
                                      and t.get("chunk_id") == base_info[qid]["top1"]),
                   "school_hit": bool(t and school in str(t.get("title", ""))
                                      + str(t.get("text", ""))),
                   "error": r.get("error")}
            records.append(row)
            by_type.setdefault(name, []).append(row)
            print("%s %-6s ok=%-5s same=%-5s school=%s"
                  % (qid, name, ok, row["same_chunk"], row["school_hit"]))

    def rate(rows, key):
        return round(sum(1 for r in rows if r[key]) / len(rows), 4) if rows else None

    variants = []
    for name, _ in VARIANTS:
        rows = by_type[name]
        variants.append({"variant": name, "cases": len(rows),
                         "usable_rate": rate(rows, "ok"),
                         "same_chunk_rate": rate(rows, "same_chunk"),
                         "school_hit_rate": rate(rows, "school_hit")})
    all_rows = records
    summary = {
        "tag": "exp11-invariance",
        "title": "检索层语义不变性：8 问 × 5 改写，措辞变化是否改变取到的资料",
        "embedding_model": "nomic-embed-text",
        "note": "只调用嵌入模型，不调用生成模型；生成层一致性见实验9 稳定性数据",
        "questions": len(BASES), "variants": len(VARIANTS),
        "total_searches": len(records),
        "usable_rate": rate(all_rows, "ok"),
        "same_chunk_rate": rate(all_rows, "same_chunk"),
        "school_hit_rate": rate(all_rows, "school_hit"),
        "by_variant": variants,
        "base": base_info,
    }
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT_DIR, "cases.json"), "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)
    print("语义不变性：%d 次检索，可用 %.1f%%，取件一致 %.1f%%，院校命中 %.1f%%"
          % (len(records), 100 * (summary["usable_rate"] or 0),
             100 * (summary["same_chunk_rate"] or 0),
             100 * (summary["school_hit_rate"] or 0)))


if __name__ == "__main__":
    main()
