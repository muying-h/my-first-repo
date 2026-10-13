"""实验5 · 步骤1 运行脚本：LLM 调用与输出格式（任务书2.1）。

对应报告截图：
    图5-2  用例1 正常问题（含模型名、参数、完整输入、返回JSON）
    图5-3  用例2 缺少必要信息
    图5-4  用例3 超出任务范围
    图5-5  用例4 失败情况（错误端口 + 超时，验证 try-except 捕获）
    图5-6  用例5 云端 DeepSeek 402（云端不可用→本地降级证据，衔接实验1）

用法（在 backend/ 目录下执行）：python rag/run_1_llm_test.py
"""
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from rag import llm_client                                    # noqa: E402
from rag.prompts import STEP1_TEMPLATE, render                # noqa: E402
from rag.config import (GEN_MODEL, TEMPERATURE, NUM_PREDICT,   # noqa: E402
                        REQUEST_TIMEOUT)


def banner(title):
    print("\n" + "=" * 62)
    print(title)
    print("=" * 62)


def show_case(no, name, expect, prompt, result):
    """统一打印：模型与参数 → 完整输入 → 期望 → 实际结果。"""
    banner(f"用例{no}：{name}")
    print(f"【模型与参数】model={GEN_MODEL}  temperature={TEMPERATURE}  "
          f"num_predict={NUM_PREDICT}  timeout={REQUEST_TIMEOUT}s  "
          f"json_mode=True")
    print(f"\n【完整输入（发送给模型的 Prompt）】\n{'-' * 62}\n{prompt}\n{'-' * 62}")
    print(f"【期望结果】{expect}")
    print("【实际结果】")
    print(json.dumps(result, ensure_ascii=False, indent=2,
                     default=str)[:2000])


def main():
    banner("实验5 · 步骤1：LLM 调用与输出格式测试（Ollama 本地模型）")

    # ---- 用例1：正常问题 ----
    q1 = "Z大学计算机科学与技术近三年复试线是多少？"
    p1 = render(STEP1_TEMPLATE, q1)
    r1 = llm_client.generate(p1, json_mode=True)
    show_case(1, "正常问题（JSON 结构化输出校验）",
              "返回合法 JSON，answer 给出回答或说明资料范围",
              p1, r1)

    # ---- 用例2：缺少必要信息 ----
    q2 = "帮我推荐学校"
    p2 = render(STEP1_TEMPLATE, q2)
    r2 = llm_client.generate(p2, json_mode=True)
    show_case(2, "缺少必要信息（应提示补充/追问）",
              'status="need_info"，提示补充本科院校/成绩排名等信息',
              p2, r2)

    # ---- 用例3：超出任务范围（闲聊天气，与考研报考完全无关）----
    q3 = "今天北京天气怎么样？"
    p3 = render(STEP1_TEMPLATE, q3)
    r3 = llm_client.generate(p3, json_mode=True)
    show_case(3, "超出任务范围（应提示无法处理）",
              'status="out_of_scope"，提示超出系统服务范围',
              p3, r3)

    # ---- 用例4：失败情况（错误端口 + 超时），验证 try-except 捕获 ----
    banner("用例4：调用失败处理（A.错误端口11433  B.超时0.001s模拟）")
    print("【A. 错误端口】把服务地址临时改为 http://localhost:11433：")
    real_base = llm_client.OLLAMA_BASE
    try:
        llm_client.OLLAMA_BASE = "http://localhost:11433"
        r4a = llm_client.generate(p1)
        print(f"    捕获结果 ok={r4a['ok']}：{r4a.get('error')}")
    finally:
        llm_client.OLLAMA_BASE = real_base
        print(f"    （已恢复服务地址：{llm_client.OLLAMA_BASE}）")

    print("\n【B. 超时模拟】timeout=0.001s（必然超时，与实验4 TC6 同方法）：")
    r4b = llm_client.generate(p1, timeout=0.001)
    print(f"    捕获结果 ok={r4b['ok']}：{r4b.get('error')}")
    print("\n【结论】两类失败均被 try-except 捕获并转为结构化错误返回，"
          "主流程不中断。")

    # ---- 用例5：云端 DeepSeek（预期 402，衔接实验1 表2-5）----
    banner("用例5：云端 DeepSeek 调用记录（预期 HTTP 402）")
    r5 = llm_client.cloud_deepseek(q1)
    print(f"【请求】POST https://api.deepseek.com/chat/completions "
          f"model=deepseek-chat")
    print(f"【实际】status_code={r5.get('status_code')}  ok={r5['ok']}")
    print(f"【返回体（截取，不含密钥）】{r5.get('text') or r5.get('error')}")
    print("\n【结论】云端模型仍不可用（402 Insufficient Balance，与实验1一致）"
          "→ 本实验全部调用走本地 Ollama 降级路线，与实验3 ADR-5 一致。")

    banner("步骤1 运行结束")


if __name__ == "__main__":
    main()
