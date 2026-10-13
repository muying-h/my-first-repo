"""检索模块（实验5 · 对应任务书2.4）：关键词 + 向量混合检索。

选择理由（报告3.4节）：
- 纯关键词匹配无法处理同义表达，纯向量检索对"Z大学/W大学"这类代号区分
  不够稳（nomic-embed-text 对中文短代号语义不敏感），二者结合互补；
- 关键词：基于领域词表 + 词频统计的轻量匹配，不引入分词依赖；
- 向量：nomic-embed-text 分别编码片段与问题（768维），余弦相似度排序；
- 综合得分 = 0.6×余弦 + 0.4×关键词归一分；
- 相关性判断（经样例检查校准，见报告3.4节）：初版用 Top1 余弦 >= 0.5，
  抽查发现无关问题"今天天气怎么样"Top1 余弦也有 0.621（小索引上 nomic
  向量普遍偏近）会被误放行；校准版改为 Top1 综合分 >= FINAL_THRESHOLD(0.5)，
  要求语义与关键词双信号同时达到基本相关程度，否则返回"资料不足"。
"""
import json
import math
import os
import re
import time

from rag.config import TOP_K, SIM_THRESHOLD, FINAL_THRESHOLD, EMBED_MODEL
from rag import llm_client

# 领域词表：考试科目、专业名、关键指标等（覆盖知识库全部核心实体）
LEXICON = [
    "计算机科学与技术", "计算机技术", "软件工程", "人工智能", "计算机类",
    "学硕", "专硕", "全日制", "复试线", "复试分数线", "复试", "报录比",
    "招生人数", "招生简章", "招生计划", "学费", "学制", "考试科目",
    "初试科目", "复试比例", "差额复试", "调剂", "推免", "国家线", "院校线",
    "985", "211", "双非", "Z大学", "Y大学", "W大学", "T大学",
    "Z大", "Y大", "W大", "408", "数学一", "数学二", "英语一", "英语二",
    "最好考", "竞争", "报考", "录取", "待核实",
]
STOPWORDS = {"大学", "专业", "情况", "如何", "什么", "哪个", "多少", "比较",
             "请问", "一下", "相关", "介绍", "说明", "汇总"}


def extract_terms(question):
    """从问题中抽取关键词：词表命中 + 2字滑窗兜底（去停用词/纯数字）。"""
    terms = [t for t in LEXICON if t in question]
    segs = re.findall(r"[\u4e00-\u9fa5A-Za-z]+", question)
    for seg in segs:
        for i in range(len(seg) - 1):
            g = seg[i:i + 2]
            if g in STOPWORDS or g.isdigit():
                continue
            if any(g in t for t in terms):     # 已被更长词表词覆盖
                continue
            if g not in terms:
                terms.append(g)
    return terms


def keyword_score(chunk, terms):
    """关键词命中分：正文出现1次记1分、标题出现记2分，再按词数归一。"""
    if not terms:
        return 0.0
    raw = sum(chunk["text"].count(t) + 2 * chunk["title"].count(t)
              for t in terms)
    return min(raw / (2.0 * len(terms)), 1.0)


def cosine(a, b):
    """余弦相似度（纯 Python 实现，768维向量）。"""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def load_index(index_dir):
    """加载 chunks.json + embeddings.json。"""
    chunks_path = os.path.join(index_dir, "chunks.json")
    emb_path = os.path.join(index_dir, "embeddings.json")
    if not (os.path.exists(chunks_path) and os.path.exists(emb_path)):
        return None
    with open(chunks_path, encoding="utf-8") as f:
        chunks = json.load(f)
    with open(emb_path, encoding="utf-8") as f:
        vectors = json.load(f)
    return chunks, vectors


# 默认索引目录：backend/rag_index/
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_INDEX_DIR = os.path.join(BACKEND, "rag_index")


def search(question, index_dir=None, k=TOP_K, log_dir=None, verbose=True):
    """混合检索：返回 Top-k 片段（含分数）与相关性判断结果。"""
    t0 = time.perf_counter()
    index = load_index(index_dir or DEFAULT_INDEX_DIR)
    if index is None:
        return {"ok": False,
                "error": "知识库索引不存在，请先运行：python rag/build_kb.py"}
    chunks, vectors = index
    terms = extract_terms(question)

    qr = llm_client.embed(question)
    if not qr["ok"]:
        return {"ok": False, "error": f"问题嵌入失败：{qr['error']}"}
    qvec = qr["vector"]

    scored = []
    for c, vec in zip(chunks, vectors):
        cos = cosine(qvec, vec)
        kw = keyword_score(c, terms)
        scored.append({"chunk_id": c["chunk_id"], "doc_id": c["doc_id"],
                       "source": c["source"], "title": c["title"],
                       "section": c["section"], "text": c["text"],
                       "score_cos": round(cos, 4),
                       "score_kw": round(kw, 4),
                       "score_final": round(0.6 * cos + 0.4 * kw, 4)})
    scored.sort(key=lambda x: x["score_final"], reverse=True)
    top = scored[:k]

    # 相关性判断（校准版）：Top1 综合分低于阈值 → 资料不相关
    sufficient = bool(top) and top[0]["score_final"] >= FINAL_THRESHOLD
    elapsed = round(time.perf_counter() - t0, 2)
    result = {"ok": True, "question": question,
              "terms": terms[:12], "embed_model": EMBED_MODEL,
              "k": k, "threshold": FINAL_THRESHOLD,
              "cos_threshold_legacy": SIM_THRESHOLD,
              "sufficient": sufficient,
              "results": top, "elapsed_seconds": elapsed}

    if verbose:
        print(f"\n【检索】问题：{question}")
        print(f"【关键词】{', '.join(result['terms']) or '（无）'}")
        print(f"【排序依据】综合分 = 0.6×余弦相似度 + 0.4×关键词分；"
              f"相关性判定：Top1 综合分 ≥ {FINAL_THRESHOLD}"
              f"（语义+关键词双信号；初版单路余弦≥{SIM_THRESHOLD}已弃用）")
        for i, r in enumerate(top, 1):
            print(f"  Top{i} {r['chunk_id']} 《{r['title']}》·{r['section']}")
            print(f"      余弦={r['score_cos']:.3f}  关键词={r['score_kw']:.3f}"
                  f"  综合={r['score_final']:.3f}  来源={r['source']}")
            print(f"      预览：{r['text'][:40]}…")
        if not sufficient:
            print(f"【判断】Top1 综合分 {top[0]['score_final'] if top else 0:.3f} "
                  f"< 阈值 {FINAL_THRESHOLD} → 资料不足，无法回答"
                  f"（Top1余弦={top[0]['score_cos'] if top else 0:.3f} 仅供参照）")

    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
        path = os.path.join(log_dir, f"search_{time.strftime('%H%M%S')}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        result["log_path"] = path
    return result
