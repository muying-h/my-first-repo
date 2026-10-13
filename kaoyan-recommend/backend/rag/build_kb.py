"""知识库准备入口（实验5 · 对应任务书2.6"提供知识库准备方法"）。

完成三步：切分 → 逐条嵌入 → 保存索引。
用法（在 backend/ 目录下执行）：
    python rag/build_kb.py            # 首次构建
    python rag/build_kb.py --force    # 资料更新后强制重建
产物：
    rag_index/chunks.json     片段与元数据
    rag_index/embeddings.json 片段向量（与 chunks.json 顺序一一对应）
依赖：本地 Ollama（nomic-embed-text 已 pull），requests。
"""
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from rag import llm_client                    # noqa: E402
from rag.split_docs import split_all, print_stats  # noqa: E402
from rag.config import EMBED_MODEL            # noqa: E402

KB_DIR = os.path.join(BACKEND, "docs_kb")
INDEX_DIR = os.path.join(BACKEND, "rag_index")


def prepare(force=False):
    """构建知识库索引。返回统计 dict；Ollama 不可用时返回错误 dict。"""
    print("=" * 62)
    print("[1/3] 切分知识库资料（docs_kb/*.md）")
    print("=" * 62)
    chunks, stats = split_all(KB_DIR, INDEX_DIR)
    print_stats(stats)

    emb_path = os.path.join(INDEX_DIR, "embeddings.json")
    if (not force) and os.path.exists(emb_path):
        with open(emb_path, encoding="utf-8") as f:
            old = json.load(f)
        if len(old) == len(chunks):
            print(f"\n[跳过] 已存在 {len(old)} 条嵌入且片段数一致"
                  f"（如需重建请加 --force）")
            return stats
        print(f"\n[提示] 片段数已变化（{len(old)}→{len(chunks)}），自动重新嵌入")

    print("=" * 62)
    print(f"[2/3] 逐条嵌入（模型：{EMBED_MODEL}，共 {len(chunks)} 条）")
    print("=" * 62)
    vectors, failed = [], 0
    for i, c in enumerate(chunks, 1):
        r = llm_client.embed(c["text"])
        if not r["ok"]:
            failed += 1
            print(f"  ({i}/{len(chunks)}) {c['chunk_id']} 嵌入失败：{r['error']}")
            vectors.append(None)
        else:
            vectors.append(r["vector"])
            print(f"  ({i}/{len(chunks)}) {c['chunk_id']} "
                  f"嵌入成功（{len(r['vector'])} 维）")

    print("=" * 62)
    print("[3/3] 保存索引")
    print("=" * 62)
    if failed:
        print(f"[失败] {failed} 条嵌入失败，索引不保存。"
              f"请确认 Ollama 已启动且已执行 ollama pull {EMBED_MODEL}")
        return {"error": f"{failed} 条嵌入失败"}
    with open(emb_path, "w", encoding="utf-8") as f:
        json.dump(vectors, f)
    print(f"[完成] chunks.json（{len(chunks)} 片段）+ embeddings.json"
          f"（{len(chunks)}×768）已保存至 rag_index/")
    return stats


if __name__ == "__main__":
    prepare(force="--force" in sys.argv)
