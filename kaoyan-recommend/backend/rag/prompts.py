"""Prompt 模板与上下文组织（实验5 · 对应任务书2.2）。

模板清单：
- V1_TEMPLATE    初版模板（无格式约束），仅用于"修改前"对照运行（图5-9）；
- V2_TEMPLATE    修订版，明确【任务要求】【资料】【用户问题】【回答格式】
                 【信息不足处理】四段，RAG 链路实际使用（图5-7/5-8/5-10）；
- DIRECT_TEMPLATE 对比测试 A 组（直接调用）模板：与 V2 同模型同参数，
                 差异仅为不含【资料】段、不要求来源引用（见报告3.5节）；
- STEP1_TEMPLATE 任务书2.1 的知识问答模板（要求输出 JSON，图5-2）。

Prompt 修改记录（原版/原因/修改内容/结果变化）见报告表3-2；
上下文精简对比见报告3.2节与图5-11。
"""

# ---- v1 初版：无"仅根据资料"约束、无格式要求，回答冗长且易编造 ----
V1_TEMPLATE = """你是一个考研咨询助手，请回答用户的问题。
【资料】
{context}
【用户问题】
{question}
"""

# ---- v2 修订版：RAG 链路实际使用 ----
V2_TEMPLATE = """【任务要求】
你是考研院校咨询助手。仅根据【资料】中的信息回答问题，资料中没有的信息一律不得编造。回答简洁，不超过150字。

【资料】
{context}

【用户问题】
{question}

【回答格式】
先给出结论，再用一句话说明依据；若引用了资料，在回答末尾标注来源编号，格式如 [来源1] 或 [来源1][来源2]。

【信息不足处理】
若【资料】不足以回答问题，直接回复："资料不足，无法回答"，并用一句话说明需要补充什么资料。
"""

# ---- A 组（直接调用）模板：无【资料】段、无来源引用要求 ----
DIRECT_TEMPLATE = """【任务要求】
你是考研院校咨询助手，请根据你已有的知识回答问题；不确定的信息请明确说明"不确定"，不得编造具体数字。回答简洁，不超过150字。

【用户问题】
{question}

【回答格式】
先给出结论，再用一句话说明依据。

【信息不足处理】
若缺少回答所必需的信息（如本科院校、专业、成绩排名、意向地区），请先向用户追问补充。
"""

# ---- 任务书2.1 知识问答模板：输出 JSON 结构化结果（延续实验4 AI 适配器设计）----
# 说明：0.5b 小模型对"负向表述+单示例"容易锚定到 out_of_scope（见报告3.2节
# Prompt 修改记录），终版改为"正向判断规则 + 三个分类各一个 few-shot 示例"。
STEP1_TEMPLATE = """你是考研院校推荐系统的问答助手，只服务考研院校报考咨询。请按示例格式判断并回答。
判断规则：
- 询问院校、专业、复试线、报录比等考研信息且问题本身清楚：status=ok，直接回答；
- 想咨询考研但缺少本科院校、专业、成绩排名、意向地区等必要信息：status=need_info，列出需要补充的信息；
- 与考研报考无关（闲聊天气、写诗、写代码爬虫等）：status=out_of_scope，回复超出服务范围。

【用户问题】
{question}

只输出一个 JSON 对象（字段 answer 为中文回复，字段 status 取 ok / need_info / out_of_scope 之一）：
示例一
{{"answer":"Z大学计算机科学与技术2023至2025年复试线为338、341、345分，呈上升趋势。","status":"ok"}}
示例二
{{"answer":"请补充您的本科院校、专业、成绩排名和意向地区，我再为您推荐院校。","status":"need_info"}}
示例三
{{"answer":"该问题超出本系统服务范围，我仅提供考研报考咨询。","status":"out_of_scope"}}
"""


def render(template, question, context=""):
    """渲染模板为最终发送给模型的完整输入。"""
    return template.format(question=question, context=context)


def build_rag_prompt(question, chunks):
    """把检索片段组织成带来源编号的上下文，并渲染 v2 模板。

    chunks: [{'chunk_id','title','source','text'}, ...]（按综合得分降序）
    返回 (prompt, context_str, stats)
    """
    lines = []
    for i, c in enumerate(chunks, 1):
        lines.append(f"[来源{i}] 《{c['title']}》（{c['source']}）\n{c['text']}")
    context = "\n\n".join(lines)
    prompt = V2_TEMPLATE.format(context=context, question=question)
    stats = {"n_chunks": len(chunks), "context_chars": len(context),
             "prompt_chars": len(prompt)}
    return prompt, context, stats
