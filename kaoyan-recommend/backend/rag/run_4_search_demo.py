"""实验5 · 步骤4 运行脚本：检索过程演示（任务书2.4）。

对应报告截图：
    图5-15 一次查询的检索过程（Top-3 片段 + 排序依据 + 阈值判断）

包含两个查询：
    ① 相关问题：展示 Top-3 检索与得分；
    ② 无关问题："今天天气怎么样" → Top1 余弦低于阈值 → 资料不足。

用法（在 backend/ 目录下执行）：python rag/run_4_search_demo.py
前置：python rag/build_kb.py 已完成（rag_index/ 存在）。
"""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from rag.search import search                        # noqa: E402
from rag.config import TOP_K, FINAL_THRESHOLD         # noqa: E402

INDEX_DIR = os.path.join(BACKEND, "rag_index")
LOG_DIR = os.path.join(BACKEND, "rag", "run_log")

QUERIES = [
    "Z大学计算机科学与技术专业复试线是多少？",
    "今天天气怎么样？",
]


def main():
    print("=" * 62)
    print("实验5 · 步骤4：检索过程演示（关键词 + 向量混合检索）")
    print(f"k={TOP_K}，相关性判定：Top1 综合分 ≥ {FINAL_THRESHOLD}"
          f"（综合分=0.6×余弦+0.4×关键词；初版单路余弦阈值经样例检查已校准）")
    print("=" * 62)
    for q in QUERIES:
        res = search(q, INDEX_DIR, verbose=True, log_dir=LOG_DIR)
        if not res.get("ok"):
            print(f"\n[失败] {res.get('error')}")
            return
    print("\n【说明】检索片段只代表'语义/关键词相近'，是否真正可答还取决于"
          "片段内容与问题的匹配（由阈值+人工抽查判断，见报告3.4节）；"
          "无关问题被阈值拦截，触发'资料不足'路径。")


if __name__ == "__main__":
    main()
