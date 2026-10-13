"""RAG 问答链路（实验5 · 对应任务书2.4/2.6，本实验核心）。

完整链路：问题输入 → 检索 → 上下文组织 → 模型调用 → 带出处回答。
中间产物（检索片段、实际上下文、最终回答）保存至 rag/run_log/。

失败与降级设计（呼应实验3 NFR7/ADR-5）：
- 索引缺失      → 返回错误并提示先运行 python rag/build_kb.py；
- Top1 综合分<阈值 → sufficient=False，回答"资料不足，无法回答"；
- 模型超时/断连  → ok=False，上层（views.py / rag_ask 命令）按降级逻辑处理。
"""
import json
import os
import re
import time

from rag.config import TOP_K, SIM_THRESHOLD, CONTEXT_MAX_CHARS, GEN_MODEL, \
    TEMPERATURE, NUM_PREDICT
from rag import llm_client
from rag.prompts import V2_TEMPLATE
from rag.search import search

RUN_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_log")
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_DIR = os.path.join(BACKEND, "rag_index")


def build_context(results, max_chars=CONTEXT_MAX_CHARS, verbose=True):
    """把 Top-k 片段组织为带来源编号的上下文；超长时丢弃综合分最低的片段。"""
    lines, kept, total = [], [], 0
    for r in results:                      # 已按综合分降序
        block = f"[来源{len(kept) + 1}] 《{r['title']}》（{r['source']}）\n{r['text']}"
        if kept and total + len(block) > max_chars:
            if verbose:
                print(f"  [上下文精简] 丢弃片段 {r['chunk_id']}"
                      f"（综合分 {r['score_final']:.3f}），"
                      f"当前 {total}/{max_chars} 字符")
            continue
        lines.append(block)
        kept.append(r)
        total += len(block)
    return "\n\n".join(lines), kept, total


def check_citations(answer, sources):
    """引用可靠性检查：回答中的 [来源n] 是否都对应真实片段。"""
    cited = sorted(set(re.findall(r"\[来源(\d+)\]", answer)))
    valid = [n for n in cited if 1 <= int(n) <= len(sources)]
    return {"cited": cited, "valid": valid,
            "reliable": len(cited) == len(valid)}


def ask(question, k=TOP_K, verbose=True, save_log=True):
    """RAG 完整链路入口。返回结构化结果 dict，永不抛异常。"""
    t0 = time.perf_counter()

    # ---- 步骤1：检索 ----
    if verbose:
        print("=" * 62)
        print(f"【问题输入】{question}")
        print("=" * 62)
    res = search(question, INDEX_DIR, k=k, verbose=verbose)
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error", "检索失败"),
                "question": question, "sources": []}
    retrieval = {"terms": res["terms"], "k": res["k"],
                 "threshold": res["threshold"],
                 "sufficient": res["sufficient"],
                 "results": [{"chunk_id": r["chunk_id"], "title": r["title"],
                              "source": r["source"],
                              "score_cos": r["score_cos"],
                              "score_kw": r["score_kw"],
                              "score_final": r["score_final"]}
                             for r in res["results"]]}

    # ---- 步骤2：相关性不足 → 资料不足（不编造）----
    if not res["sufficient"]:
        answer = ("资料不足，无法回答。知识库中没有与该问题足够相关的资料；"
                  "若咨询考研报考，请补充具体院校、专业等关键信息，或明确"
                  "您的衡量标准（如按复试线还是报录比比较）。")
        result = {"ok": True, "sufficient": False, "question": question,
                  "answer": answer, "sources": [], "retrieval": retrieval,
                  "elapsed_seconds": round(time.perf_counter() - t0, 2)}
        if verbose:
            print("\n【回答】" + answer)
            print("（判断依据：Top1 综合分低于阈值，拒绝作答，不编造答案）")
        if save_log:
            _save(result, tag="insufficient")
        return result

    # ---- 步骤3：上下文组织 ----
    context, kept, ctx_chars = build_context(res["results"], verbose=verbose)
    if verbose:
        print(f"\n【上下文组织】注入 {len(kept)} 个片段，共 {ctx_chars} 字符：")
        for i, r in enumerate(kept, 1):
            print(f"  [来源{i}] {r['chunk_id']} 《{r['title']}》"
                  f"（{r['source']}）")

    # ---- 步骤4：模型调用 ----
    prompt = V2_TEMPLATE.format(context=context, question=question)
    if verbose:
        print(f"\n【模型调用】{GEN_MODEL} temperature={TEMPERATURE} "
              f"num_predict={NUM_PREDICT}（Prompt 共 {len(prompt)} 字符）")
    gen = llm_client.generate(prompt)
    if not gen["ok"]:
        return {"ok": False, "error": gen["error"], "question": question,
                "sources": [], "retrieval": retrieval,
                "context_chars": ctx_chars}
    answer = gen["text"].strip()

    # ---- 步骤5：带出处回答 ----
    sources = [{"no": f"[来源{i}]", "chunk_id": r["chunk_id"],
                "title": r["title"], "source": r["source"]}
               for i, r in enumerate(kept, 1)]
    citation = check_citations(answer, sources)
    elapsed = round(time.perf_counter() - t0, 2)
    result = {"ok": True, "sufficient": True, "question": question,
              "answer": answer, "sources": sources,
              "citation_check": citation, "retrieval": retrieval,
              "context_chars": ctx_chars,
              "prompt_chars": len(prompt),
              "meta": gen["meta"], "elapsed_seconds": elapsed}

    if verbose:
        print("\n【回答】")
        print(answer)
        print("\n【出处】")
        for s in sources:
            print(f"  {s['no']} {s['chunk_id']} 《{s['title']}》"
                  f"（{s['source']}）")
        print(f"\n【引用检查】回答引用 {citation['cited'] or '无'}，"
              f"{'全部对应真实片段' if citation['reliable'] else '存在无效引用！'}")
        print(f"【耗时】{elapsed}s（生成 {gen['meta'].get('eval_count')} token）")
        print("【中间产物】已保存 rag/run_log/")

    if save_log:
        _save(result, tag="ask")
    return result


def _save(result, tag="ask"):
    """中间产物落盘：检索片段 + 实际上下文 + 最终回答。"""
    try:
        os.makedirs(RUN_LOG, exist_ok=True)
        path = os.path.join(
            RUN_LOG,
            f"{tag}_{time.strftime('%m%d_%H%M%S')}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        result["log_path"] = path
    except OSError:
        pass
