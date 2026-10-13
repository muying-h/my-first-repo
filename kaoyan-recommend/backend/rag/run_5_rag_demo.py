"""实验5 · 步骤4 运行脚本：RAG 完整链路演示（任务书2.4）。

对应报告截图：
    图5-16 完整链路终端日志（问题输入→检索→上下文→调用→回答）
    图5-17 带来源引用的最终回答与引用检查

用法（在 backend/ 目录下执行）：python rag/run_5_rag_demo.py
前置：python rag/build_kb.py 已完成。
"""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from rag.answer import ask  # noqa: E402

QUESTION = "W大学计算机技术2025年复试线是多少？招生人数有多少？"


def main():
    print("*" * 62)
    print("实验5 · 步骤4：RAG 完整链路演示")
    print("流程：问题输入 → 检索 → 上下文组织 → 模型调用 → 回答返回")
    print("*" * 62)
    result = ask(QUESTION, verbose=True)
    if result.get("ok"):
        print("\n【本次链路留痕】")
        print(f"  检索片段：{[r['chunk_id'] for r in result['retrieval']['results']]}")
        print(f"  实际上下文：{result['context_chars']} 字符")
        print(f"  最终回答：{result['answer'][:50]}…（全文见上方）")
        print(f"  中间产物：{result.get('log_path', 'run_log/ 下已保存')}")
    else:
        print(f"\n[降级] {result.get('error')}")


if __name__ == "__main__":
    main()
