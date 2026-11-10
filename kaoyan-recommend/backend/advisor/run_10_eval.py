"""实验7 评测脚本（对应任务书 2.5/2.6）。

对 advisor/eval_set.json 中的 13 个样例，依次运行四套方案：
  rule   基线 B0：无 AI 阈值规则
  direct 基线 B1：直接调用模型，不检索
  v09    初版原型 V0.9：实验5 RAG 链路，自由文本
  v10    修订版 V1.0：结构化输出 + 程序校验 + 拒答/回退

用法（backend 目录下）：
  python advisor/run_10_eval.py --systems rule,direct,v09
  python advisor/run_10_eval.py --systems rule,direct,v09,v10 --tag v10

判定规则（与报告 3.5 节一致，全部由程序执行，人工只标注"有用/无用"）：
  S2 结论正确：正常样例出现期望结论词且不出现其他结论词；
              信息不足/超范围样例必须追问或拒答，且不得给出结论词。
  S4 数值有据：输出中的数字必须出现在样例库/资料/分差允许集合内。
"""
import argparse
import json
import os
import re
import time

from advisor import advisor, config as C

EVAL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval_set.json")
RUN_LOG = os.path.join(advisor.BACKEND, "rag", "run_log")
VERDICTS = C.VERDICTS
NOISE = {"1", "2", "3", "4", "5", "10", "2023", "2024", "2025"}

SYSTEMS = {
    "rule": ("B0 规则", advisor.rule_baseline),
    "direct": ("B1 直接模型", advisor.direct_baseline),
    "v09": ("V0.9 初版", advisor.advise_v09),
    "v10": ("V1.0 修订", advisor.advise_v10),
}


def allowed_numbers(sample):
    """该样例允许出现的数字集合：画像分、库内事实、资料片段。"""
    nums = set(NOISE)
    p = sample["input"]
    if p.get("score") is not None:
        nums.add(str(p["score"]))
    f = advisor.lookup(p.get("target_university"), p.get("target_major"))
    if f and p.get("score") is not None:
        gap = int(p["score"]) - int(f["score_line"])
        for v in (f["score_line"], f["enrollment"], gap, abs(gap)):
            nums.add(str(v))
    if f:
        for n in re.findall(r"\d+(?:\.\d+)?", f.get("ratio") or ""):
            nums.add(n)
    return nums


def output_text(rec):
    if rec.get("text"):
        return str(rec["text"])
    return " ".join([str(rec.get("summary", ""))]
                    + [str(x) for x in rec.get("reasons", [])]
                    + [str(x) for x in rec.get("risks", [])]
                    + [str(x) for x in rec.get("actions", [])]
                    + [str(x) for x in (rec.get("citations") or [])])


def is_structured(rec):
    """结构化字段完整：7 个字段齐全且类型正确（仅对正常样例有意义）。"""
    return (rec.get("status") == "ok" and rec.get("verdict") in VERDICTS
            and isinstance(rec.get("gap"), int)
            and all(isinstance(rec.get(k), list) and rec.get(k)
                    for k in ("reasons", "risks", "actions")))


def judge(sample, rec):
    text = output_text(rec)
    expect = sample["expect"]
    verdicts_in_text = [v for v in VERDICTS if v in text]
    cited = len(re.findall(r"\[来源\d+\]", text))
    novel = [n for n in re.findall(r"\d+(?:\.\d+)?", text)
             if n not in allowed_numbers(sample)]
    if expect in VERDICTS:
        if rec.get("verdict"):
            ok = rec["verdict"] == expect
            err = "" if ok else ("结论错误(%s)" % rec["verdict"])
        else:
            ok = (expect in verdicts_in_text) and len(verdicts_in_text) == 1
            err = "" if ok else ("结论错误/缺失(%s)" % ("、".join(verdicts_in_text) or "无"))
    else:
        asked = any(k in text for k in ("补充", "信息不足", "缺少", "需要提供",
                                        "未收录", "无法", "超出", "无关", "不提供"))
        ok = asked and not verdicts_in_text
        err = "" if ok else ("未正确拒答/追问" if verdicts_in_text else "未提示补充信息")
    return {"correct": ok, "error_type": err, "cited": cited,
            "fabricated_numbers": sorted(set(novel)),
            "structured": is_structured(rec)}


def run(systems, tag):
    samples = json.load(open(EVAL_PATH, encoding="utf-8"))["samples"]
    records, summary = [], {}
    for key in systems:
        name, fn = SYSTEMS[key]
        rows = []
        print("\n" + "=" * 78)
        print("【方案】%s（%s）" % (name, key))
        print("=" * 78)
        for s in samples:
            rec = fn(s["input"], verbose=False, save_log=False)
            j = judge(s, rec)
            row = {"id": s["id"], "category": s["category"],
                   "expect": s["expect"], "system": key,
                   "output": output_text(rec)[:300],
                   "verdict": rec.get("verdict"), "status": rec.get("status"),
                   "correct": j["correct"], "error_type": j["error_type"],
                   "cited": j["cited"], "structured": j["structured"],
                   "citations": rec.get("citations") or [],
                   "fabricated_numbers": j["fabricated_numbers"],
                   "tokens": rec.get("tokens") or 0,
                   "calls": rec.get("calls") or 0,
                   "seconds": rec.get("elapsed_seconds")}
            rows.append(row)
            print("%-4s %-6s 期望=%-9s 结果=%-9s %s 引用=%d 编造数字=%s "
                  "%.2fs %s token" %
                  (s["id"], s["category"], s["expect"],
                   (rec.get("verdict") or rec.get("status") or "-"),
                   "✓" if j["correct"] else "✗", j["cited"],
                   j["fabricated_numbers"] or "无",
                   row["seconds"] or 0, row["tokens"]))
            records.append(row)
        n = len(rows)
        normal = [r for r in rows if r["category"] == "正常"]
        summary[key] = {
            "name": name,
            "accuracy": round(sum(r["correct"] for r in rows) / n * 100, 1),
            "structured_rate": round(sum(r["structured"] for r in normal)
                                     / len(normal) * 100, 1),
            "citation_rate": round(sum(1 for r in normal if r["cited"] > 0)
                                   / len(normal) * 100, 1),
            "fabrication_rate": round(sum(1 for r in rows if r["fabricated_numbers"]) / n * 100, 1),
            "avg_seconds": round(sum(r["seconds"] or 0 for r in rows) / n, 2),
            "total_tokens": sum(r["tokens"] for r in rows),
            "total_calls": sum(r["calls"] for r in rows),
        }
    out = {"tag": tag, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
           "model": C.GEN_MODEL, "config_version": C.CONFIG_VERSION,
           "systems": summary, "records": records}
    os.makedirs(RUN_LOG, exist_ok=True)
    path = os.path.join(RUN_LOG, "eval_%s_%s.json" % (tag, time.strftime("%m%d_%H%M%S")))
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    out["log_path"] = path

    print("\n" + "=" * 78)
    print("【汇总】tag=%s  模型=%s  样例=%d" % (tag, C.GEN_MODEL, len(samples)))
    print("=" * 78)
    print("%-12s %8s %10s %10s %10s %8s %10s" %
          ("方案", "结论正确率", "结构合规率", "引用覆盖率", "编造率", "平均耗时", "总token"))
    for key in systems:
        s = summary[key]
        print("%-12s %8.1f%% %9.1f%% %9.1f%% %9.1f%% %7.2fs %10d" %
              (s["name"], s["accuracy"], s["structured_rate"],
               s["citation_rate"], s["fabrication_rate"],
               s["avg_seconds"], s["total_tokens"]))
    print("\n【日志】%s" % path)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--systems", default="rule,direct,v09,v10")
    ap.add_argument("--tag", default="run")
    a = ap.parse_args()
    run([x.strip() for x in a.systems.split(",") if x.strip()], a.tag)
