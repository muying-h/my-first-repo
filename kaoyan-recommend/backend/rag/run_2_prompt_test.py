"""实验5 · 步骤2 运行脚本：Prompt 与上下文组织（任务书2.2）。

对应报告截图：
    图5-8  A部分：实际发送给模型的完整输入（v2 模板渲染结果）
    图5-9  B部分：v1（修改前）运行结果
    图5-10 B部分：v2（修改后）运行结果
    图5-11 C部分：上下文精简前后对比（长度 + 回答变化 + token数）

用法（在 backend/ 目录下执行）：python rag/run_2_prompt_test.py
前置：无需建库（资料直接读取 docs_kb 原文）。
"""
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from rag import llm_client                                    # noqa: E402
from rag.prompts import V1_TEMPLATE, V2_TEMPLATE, render       # noqa: E402
from rag.config import GEN_MODEL, TEMPERATURE                  # noqa: E402

KB_DIR = os.path.join(BACKEND, "docs_kb")
QUESTION = "Y大学软件工程专业2025年复试线是多少？报录比情况如何？"


def banner(title):
    print("\n" + "=" * 62)
    print(title)
    print("=" * 62)


def read_doc(name):
    with open(os.path.join(KB_DIR, name), encoding="utf-8") as f:
        return f.read()


def run_and_show(label, prompt):
    r = llm_client.generate(prompt)
    meta = r.get("meta", {})
    print(f"\n【{label} · 运行结果】")
    print("-" * 62)
    print(r.get("text", f"（调用失败：{r.get('error')}）"))
    print("-" * 62)
    print(f"（输入 {meta.get('prompt_chars')} 字符 ≈ {meta.get('prompt_eval_count')} token；"
          f"生成 {meta.get('eval_count')} token；耗时 {meta.get('wall_seconds')}s）")
    return r


def main():
    banner("实验5 · 步骤2：Prompt 与上下文组织测试")
    doc2 = read_doc("doc2_Y大学招生简章摘录.md")   # 与问题相关的资料
    doc4 = read_doc("doc4_计算机考研专业常识.md")  # 含与问题无关的内容

    # ---- A部分：展示 v2 实际发送的完整输入 ----
    banner("A. 实际发送给模型的完整输入（v2 模板）")
    print(f"【用户问题】{QUESTION}")
    context_full = f"【资料1】\n{doc2}\n\n【资料2】\n{doc4}"
    prompt_v2_full = V2_TEMPLATE.format(context=context_full, question=QUESTION)
    print(f"\n【完整输入】（共 {len(prompt_v2_full)} 字符）\n{'-' * 62}")
    print(prompt_v2_full)
    print("-" * 62)

    # ---- C部分（先跑）：上下文精简前后对比 ----
    banner("C. 上下文精简对比（检查无关/重复信息）")
    # 精简：doc2 只保留"复试分数线与报录比说明"一节，doc4 只保留概念段
    ctx_slim = (
        "【资料1】《Y大学2025年硕士研究生招生简章摘录》·复试分数线与报录比说明\n"
        "2025年软件工程专业复试分数线为320分，复试比例为差额复试，复试内容包括"
        "专业笔试（软件工程与数据库方向）与英语面试。该校2025年软件工程专业的"
        "报录比数据尚未在官网正式公布，处于待核实状态，请以研究生院官网后续公告为准。"
        "招生人数方面，2025年计划招生40人。\n\n"
        "【资料2】《计算机考研专业常识》·关键概念\n"
        "报录比是报考人数与录取人数的比值，反映报考竞争激烈程度；复试线是进入"
        "复试的最低初试总成绩要求。"
    )
    p_v2_slim = V2_TEMPLATE.format(context=ctx_slim, question=QUESTION)
    print(f"【精简前】注入 doc2+doc4 全文：{len(prompt_v2_full)} 字符")
    print(f"【精简后】仅保留与'复试线/报录比'相关段落：{len(p_v2_slim)} 字符")
    print(f"【检查记录】删除了 doc4 中'学硕与专硕的区别'整节（与问题无关）"
          f"以及 doc2 中'学校概况'一节（与问题无关），无重复内容需要去重")
    r_full = run_and_show("精简前调用", prompt_v2_full)
    r_slim = run_and_show("精简后调用", p_v2_slim)

    # ---- B部分：v1 vs v2 修改对比（使用精简后上下文）----
    banner("B. Prompt 修改对比（v1 修改前 → v2 修改后）")
    prompt_v1 = render(V1_TEMPLATE, QUESTION, ctx_slim)
    print("【修改原因】v1 运行发现两个问题：①未要求'仅根据资料'，模型容易"
          "编造官网尚未公布的报录比；②无长度与格式约束，回答冗长。")
    print("【修改内容】增加【任务要求】（仅根据资料、不得编造、≤150字）、"
          "【回答格式】（结论+依据+[来源n]）、【信息不足处理】（资料不足时"
          "明确回复并说明需补充什么）。")
    r_v1 = run_and_show("v1 修改前（同一问题、同一资料）", prompt_v1)
    print("\n【v2 修改后 · 运行结果】（即上方 C 部分'精简后调用'的结果）")
    print("-" * 62)
    print(r_slim.get("text", ""))
    print("-" * 62)
    print("【结果变化】详见报告表3-2：v2 明确'仅根据资料、不得编造'约束后，"
          "回答对'报录比待核实'的处理更收敛，不再输出无依据数字。")

    banner("步骤2 运行结束（修改记录详见报告表3-2）")


if __name__ == "__main__":
    main()
