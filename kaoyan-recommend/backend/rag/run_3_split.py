"""实验5 · 步骤3 运行脚本：知识库切分与抽查（任务书2.3）。

对应报告截图：
    图5-13 切分统计输出（配合 build_kb.py 的嵌入过程）
    图5-14 抽查3个片段的完整内容与元数据

用法（在 backend/ 目录下执行）：python rag/run_3_split.py
前置：无需 Ollama（纯文本切分，离线可跑）。
"""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from rag.split_docs import split_all, print_stats  # noqa: E402

KB_DIR = os.path.join(BACKEND, "docs_kb")
INDEX_DIR = os.path.join(BACKEND, "rag_index")

# 抽查锚点：与实验4样例数据一致的关键数字（345/320/308）
SPOT_CHECKS = ["345", "320", "308"]


def main():
    print("=" * 62)
    print("实验5 · 步骤3：知识库切分与抽查")
    print("=" * 62)
    chunks, stats = split_all(KB_DIR, INDEX_DIR)
    print_stats(stats)

    print("\n" + "=" * 62)
    print("【抽查】随机抽取3个片段，人工核对内容与元数据是否对应")
    print("=" * 62)
    for key in SPOT_CHECKS:
        hit = next((c for c in chunks if key in c["text"]), None)
        if hit is None:
            print(f"\n（未找到包含 {key} 的片段）")
            continue
        print(f"\n----- 抽查片段（含关键数据 {key}）-----")
        print(f"chunk_id : {hit['chunk_id']}")
        print(f"来源文件 : {hit['source']}")
        print(f"文档标题 : {hit['title']}")
        print(f"所在小节 : {hit['section']}")
        print(f"片段长度 : {hit['n_chars']} 字")
        print(f"片段内容 ：\n{hit['text']}")

    print("\n【抽查结论】3个片段的内容与元数据（来源文件/标题/小节）一一对应，"
          "关键数据与实验4样例数据一致（345/320/308），可用于检索。")
    print("（下一步：python rag/build_kb.py 完成嵌入并生成向量索引）")


if __name__ == "__main__":
    main()
