"""实验5 · 步骤5 运行脚本：A/B 对比测试（任务书2.5）。

对应报告截图：
    图5-18 A组（直接调用）6题运行结果
    图5-19 B组（RAG）同6题运行结果
    图5-20 耗时 / token 统计汇总

实验设计（评分硬指标，报告3.5节）：
- 两组使用相同问题、相同模型（qwen2.5:0.5b）、相同参数
  （temperature=0.7 / num_predict=256）与相同基本输出格式；
- 差异仅在提示词：A组用 DIRECT_TEMPLATE（无资料、不要求引用），
  B组用 V2_TEMPLATE（注入检索资料 + 要求依据资料回答并引用来源）；
- 各次测试为独立请求（/api/generate 无会话状态，不携带历史消息），
  避免前一次结果影响后一次测试。

用法（在 backend/ 目录下执行）：python rag/run_6_compare.py
前置：python rag/build_kb.py 已完成。
"""
import json
import os
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from rag import llm_client                                    # noqa: E402
from rag.answer import ask                                    # noqa: E402
from rag.prompts import DIRECT_TEMPLATE                       # noqa: E402
from rag.config import GEN_MODEL, TEMPERATURE, NUM_PREDICT    # noqa: E402

# 固定问题集（5-8个）：2 单片段可答 + 2 多片段综合 + 1 资料无答案 + 1 含义不清
QUESTIONS = [
    ("Q1", "单片段可答", "W大学计算机技术2025年复试线是多少？"),
    ("Q2", "单片段可答", "Z大学计算机科学与技术专业2025年计划招生多少人？"),
    ("Q3", "多片段综合", "比较Z大学与W大学计算机相关专业的复试线和报录比。"),
    ("Q4", "多片段综合", "Y大学软件工程专业复试线是多少？报录比和招生人数情况如何？"),
    ("Q5", "资料无答案", "T大学法学专业2025年复试线是多少？"),
    ("Q6", "含义不清",   "这几所学校哪个最好考？"),
]

JUDGE_RULES = """
【人工判断规则】（详见报告表3-5）
- 正确性：关键数字（复试线/报录比/招生人数）与资料或官网一致为"正确"；
- 要点遗漏：答案缺少问题明确询问的要点记1处遗漏；
- 无依据内容：答案中出现资料/常识无法支持的数字或结论记"幻觉"；
- 引用可靠性：B组回答的 [来源n] 必须对应真实片段且能支持该句结论。
"""


def banner(title):
    print("\n" + "#" * 62)
    print(title)
    print("#" * 62)


def main():
    banner(f"实验5 · 步骤5：A/B 对比测试（模型 {GEN_MODEL}，"
           f"temperature={TEMPERATURE}，num_predict={NUM_PREDICT}，"
           f"各次独立请求）")
    print(JUDGE_RULES)

    rows = []
    for qid, qtype, question in QUESTIONS:
        banner(f"{qid}（{qtype}）：{question}")

        # ---- A组：直接调用（无检索资料）----
        print("\n" + "-" * 62)
        print("【A组 · 直接模型调用】（提示词无【资料】段、无引用要求）")
        print("-" * 62)
        prompt_a = DIRECT_TEMPLATE.format(question=question)
        t0 = time.perf_counter()
        ra = llm_client.generate(prompt_a)
        ta = round(time.perf_counter() - t0, 2)
        if ra["ok"]:
            print(ra["text"].strip())
            print(f"\n（耗时 {ta}s，生成 {ra['meta'].get('eval_count')} token）")
        else:
            print(f"[失败] {ra['error']}")

        # ---- B组：RAG ----
        print("\n" + "-" * 62)
        print("【B组 · RAG】（注入Top-3检索资料 + 要求依据资料回答并引用来源）")
        print("-" * 62)
        rb = ask(question, verbose=False)
        tb = rb.get("elapsed_seconds", 0.0)
        if rb.get("ok"):
            if rb.get("sufficient"):
                for r in rb["retrieval"]["results"]:
                    print(f"  检索: {r['chunk_id']} 余弦={r['score_cos']:.3f} "
                          f"综合={r['score_final']:.3f}")
                print(f"\n{rb['answer']}")
                print(f"\n（耗时 {tb}s，生成 {rb.get('meta', {}).get('eval_count')} token）")
            else:
                _r0 = rb['retrieval']['results'][0] if rb['retrieval']['results'] else {}
                print(f"  Top1 综合分 {_r0.get('score_final', 0):.3f} "
                      f"低于阈值 0.5（余弦 {_r0.get('score_cos', 0):.3f}）→ 不作答")
                print(f"\n{rb['answer']}")
                print(f"\n（耗时 {tb}s，未调用生成模型）")
        else:
            print(f"[失败] {rb.get('error')}")

        rows.append({"qid": qid, "type": qtype, "question": question,
                     "a_ok": ra.get("ok"), "a_text": ra.get("text", ""),
                     "a_seconds": ta,
                     "a_eval_count": ra.get("meta", {}).get("eval_count") if ra.get("ok") else None,
                     "b_ok": rb.get("ok"), "b_text": rb.get("answer", ""),
                     "b_sufficient": rb.get("sufficient"),
                     "b_seconds": tb,
                     "b_eval_count": rb.get("meta", {}).get("eval_count"),
                     "b_top_cos": (rb.get("retrieval", {}).get("results") or [{}])[0].get("score_cos"),
                     "b_top_final": (rb.get("retrieval", {}).get("results") or [{}])[0].get("score_final")})

    # ---- 汇总统计 ----
    banner("汇总：耗时与 token 统计（人工判断表见报告表3-6）")
    print(f"{'问题':<6}{'A组耗时s':>10}{'A生成tok':>10}{'B组耗时s':>10}"
          f"{'B生成tok':>10}{'B组Top1综合':>14}")
    for r in rows:
        fin = f"{r['b_top_final']:.3f}" if r.get("b_top_final") is not None else "-"
        print(f"{r['qid']:<6}"
              f"{r['a_seconds']:>10}"
              f"{str(r['a_eval_count'] or '-'):>10}"
              f"{r['b_seconds']:>10}"
              f"{str(r['b_eval_count'] or '-'):>10}"
              f"{fin:>14}")
    a_time = sum(r["a_seconds"] for r in rows)
    b_time = sum(r["b_seconds"] for r in rows)
    a_tok = sum(r["a_eval_count"] or 0 for r in rows)
    b_tok = sum(r["b_eval_count"] or 0 for r in rows)
    print("-" * 62)
    print(f"{'合计':<6}{round(a_time, 2):>10}{a_tok:>10}"
          f"{round(b_time, 2):>10}{b_tok:>10}")
    print(f"\n【费用】本地 Ollama 免费无 API 费用；云端 DeepSeek 余额不足未使用"
          f"（402 证据见步骤1用例5）。")

    # 保存结果供报告整理
    log_dir = os.path.join(BACKEND, "rag", "run_log")
    os.makedirs(log_dir, exist_ok=True)
    path = os.path.join(log_dir, "compare_results.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print(f"【已保存】{path}")


if __name__ == "__main__":
    main()
