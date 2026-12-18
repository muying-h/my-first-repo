"""实验7 核心 AI 能力：报考可行性顾问（对应任务书 2.4 端到端主链路）。

链路：画像输入 → 前置校验（必填/是否库内院校）→ 混合检索（实验5）
      → 模型生成结构化建议 → 程序校验（字段/枚举/分差/引用/数值）
      → 校验失败回注错误重试一次 → 通过后保存建议卡片与日志。

版本：
- v0.9 初版：直接复用实验5 rag.answer.ask()，自由文本、无结构化、无程序校验；
- v1.0 修订版：本文件 advise_v10()，结构化输出 + 5 类程序校验 + 拒答分支。

所有函数返回结构化 dict、不抛异常；运行日志写入 rag/run_log/advisor_*.json。
"""
import json
import os
import re
import sqlite3
import time

from advisor import config as C
from advisor import security
from advisor import uncertainty
from advisor.prompts import V10_TEMPLATE, V11_TEMPLATE, DIRECT_TEMPLATE
from rag import llm_client
from rag.prompts import V2_TEMPLATE
from rag.search import search

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BACKEND, "db.sqlite3")
RUN_LOG = os.path.join(BACKEND, "rag", "run_log")

SQL = """
SELECT u.name, u.level, u.region, m.name, m.degree_type, m.exam_subjects,
       a.year, a.score_line, a.ratio, a.enrollment, a.pending
FROM universities_university u
JOIN universities_major m ON m.university_id = u.university_id
JOIN universities_admission a ON a.major_id = m.major_id
WHERE u.name = ? AND m.name = ?
"""


# ---------------- 基础工具 ----------------
def rule_verdict(gap):
    """程序判定规则：与 config.py 的阈值一一对应。"""
    if gap >= C.GAP_SAFE:
        return "保底"
    if gap >= C.GAP_MATCH:
        return "稳妥"
    if gap >= C.GAP_RISK:
        return "冲刺"
    return "不建议"


def lookup(university, major):
    """只读查询样例库中的院校-专业-2025 分数线记录；查不到返回 None。"""
    if not (university and major):
        return None
    con = sqlite3.connect("file:%s?mode=ro" % DB_PATH, uri=True)
    try:
        row = con.execute(SQL, (university, major)).fetchone()
    finally:
        con.close()
    if not row:
        return None
    keys = ["university", "level", "region", "major", "degree_type",
            "exam_subjects", "year", "score_line", "ratio", "enrollment",
            "pending"]
    return dict(zip(keys, row))


def format_facts(f):
    ratio = "待核实" if f["pending"] else (f["ratio"] or "无")
    return (f"院校：{f['university']}（{f['level']}，{f['region']}）\n"
            f"专业：{f['major']}（{f['degree_type']}，{f['year']}年）\n"
            f"复试线：{f['score_line']} 分；报录比：{ratio}；"
            f"招生人数：{f['enrollment']} 人\n"
            f"初试科目：{f['exam_subjects']}")


def build_query(p):
    if p.get("target_university") and p.get("target_major"):
        return ("%s%s 复试线 报录比 招生人数 考试科目 学费 学制 复试比例"
                % (p["target_university"], p["target_major"]))
    return p.get("question", "")


def profile_text(p):
    if p.get("question"):
        return p["question"]
    parts = ["目标院校：%s" % p.get("target_university", "未提供"),
             "目标专业：%s" % p.get("target_major", "未提供"),
             "初试预估分：%s" % p.get("score", "未提供"),
             "本科背景：%s" % p.get("background", "未提供"),
             "意向地区：%s" % p.get("region", "未提供")]
    return "；".join(parts)


def _numbers(text):
    return re.findall(r"\d+(?:\.\d+)?", text or "")


def normalize(data):
    """容错规整：小模型可能把数组写成字符串、把引用写成数字或嵌套数组。

    只做类型收敛，不改写任何文字内容，便于后续校验口径统一。
    """
    if not isinstance(data, dict):
        return data
    for k in ("reasons", "risks", "actions"):
        v = data.get(k)
        if isinstance(v, str):
            parts = [x.strip(" -•·") for x in re.split(r"[；;\n]", v)]
            data[k] = [x for x in parts if x] or [v.strip()]
        elif isinstance(v, list):
            data[k] = [str(x).strip() for x in v if str(x).strip()]
    flat = []

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, int):
            flat.append("[来源%d]" % x)
        elif isinstance(x, str):
            flat.extend("[来源%d]" % int(n) for n in re.findall(r"\d+", x))

    walk(data.get("citations"))
    data["citations"] = sorted(set(flat))
    if isinstance(data.get("gap"), str):
        m = re.search(r"-?\d+", data["gap"])
        data["gap"] = int(m.group()) if m else None
    if isinstance(data.get("verdict"), str):
        data["verdict"] = data["verdict"].strip()
    return data


def repair(data, sources, facts):
    """实验9 第二轮控制逻辑：引用与提示的程序侧兜底，不改写结论文字。

    - citations 缺失时用正文中的 [来源n] 回填，越界编号丢弃；
    - 报录比缺失时，把“待核实”提示提前到校验之前，避免依赖模型自觉。
    """
    if not isinstance(data, dict):
        return data
    fixes = []
    text = " ".join([str(data.get("summary", ""))]
                    + [str(x) for x in (data.get("reasons") or [])]
                    + [str(x) for x in (data.get("risks") or [])]
                    + [str(x) for x in (data.get("actions") or [])])
    orig_cites = list(data.get("citations") or [])
    valid = []
    for c in orig_cites:
        for n in re.findall(r"\d+", str(c)):
            if 1 <= int(n) <= len(sources):
                valid.append("[来源%d]" % int(n))
    markers = sorted(set(int(n) for n in re.findall(r"\[来源(\d+)\]", text)
                         if 1 <= int(n) <= len(sources)))
    if not valid and markers:
        valid = ["[来源%d]" % n for n in markers]
    data["citations"] = sorted(set(valid))
    if data["citations"] != sorted(set(orig_cites)):
        fixes.append("citations: %s -> %s" % (orig_cites, data["citations"]))
    # 结论枚举近似词纠正：0.5b 偶发把“保底”写成“稳底”等，按包含关系归一到合法值
    v = str(data.get("verdict") or "").strip()
    if v and v not in C.VERDICTS:
        for allowed in C.VERDICTS:
            if allowed in v or (allowed == "稳妥" and "稳" in v):
                data["verdict"] = allowed
                break
            if allowed == "不建议" and ("不推荐" in v or "建议不" in v):
                data["verdict"] = allowed
                break
            if allowed == "冲刺" and v == "冲":
                data["verdict"] = allowed
                break
        if data["verdict"] != v:
            fixes.append("verdict: %s -> %s" % (v, data["verdict"]))
    risks = list(data.get("risks") or [])
    if not risks:
        if facts.get("pending"):
            risks = ["报录比数据缺失，待核实，请以官网为准"]
        else:
            risks = ["复试差额比例与单科线未在资料中说明，请以官网为准"]
        fixes.append("risks: 规则补齐")
    elif facts.get("pending") and not any("待核实" in str(r) for r in risks):
        risks.append("报录比数据缺失，待核实，请以官网为准")
        fixes.append("risks: 补充待核实")
    data["risks"] = risks
    if not data.get("reasons"):
        sl, gap = facts.get("score_line"), data.get("gap")
        if sl is not None and gap is not None:
            data["reasons"] = ["%s 年复试线 %d 分" % (facts.get("year"), sl),
                               "考生预估分 %d 分，分差 %+d 分" % (int(sl) + int(gap), gap)]
        else:
            data["reasons"] = ["分数与复试线的差距已按规则核对"]
        fixes.append("reasons: 规则补齐")
    if not data.get("actions"):
        data["actions"] = ["核对复试科目与差额比例", "按分差调整目标或准备调剂"]
        fixes.append("actions: 规则补齐")
    data["repairs"] = fixes
    return data


def check_output(data, facts, sources, gap):
    """5 类程序校验，返回错误列表（空列表表示全部通过）。"""
    errors = []
    if not isinstance(data, dict):
        return ["schema: 输出不是 JSON 对象"]
    for k in ("summary", "verdict", "reasons", "risks", "actions"):
        if k not in data:
            errors.append("schema: 缺少字段 %s" % k)
    if errors:
        return errors
    if data["verdict"] not in C.VERDICTS:
        errors.append("enum: verdict=%s 不在允许取值 %s 内"
                      % (data["verdict"], "/".join(C.VERDICTS)))
    elif data["verdict"] != rule_verdict(gap):
        errors.append("verdict: 分差 %d 的规则结论是 %s，模型给出 %s；请把 verdict 改为 %s"
                      % (gap, rule_verdict(gap), data["verdict"], rule_verdict(gap)))
    if not all(isinstance(data[k], list) and data[k] for k in
               ("reasons", "risks", "actions")):
        errors.append("schema: reasons/risks/actions 必须为非空数组")
    text = " ".join([str(data.get("summary", ""))]
                    + [str(x) for x in data.get("reasons", [])]
                    + [str(x) for x in data.get("risks", [])]
                    + [str(x) for x in data.get("actions", [])])
    cited = sorted(set(int(n) for n in re.findall(r"\[来源(\d+)\]", text)))
    cites = data.get("citations") or []
    if not cites and not cited:
        errors.append("citation: 未给出任何来源引用")
    bad = [n for n in cited if n < 1 or n > len(sources)]
    bad += [int(n) for c in cites for n in re.findall(r"\d+", str(c))
            if not 1 <= int(n) <= len(sources)]
    if bad:
        errors.append("citation: 引用了不存在的来源 %s（实际 %d 段）"
                      % (sorted(set(bad)), len(sources)))
    allowed = set(_numbers(json.dumps(facts, ensure_ascii=False)))
    for s in sources:
        allowed |= set(_numbers(s.get("text", "")))
    allowed |= {str(gap), str(abs(gap)), str(facts["score_line"]),
                str(facts["enrollment"]),
                str(int(facts["score_line"]) + gap)}
    allowed |= {"1", "2", "3", "4", "5", "2023", "2024", "2025"}
    novel = [n for n in _numbers(text) if n not in allowed]
    if novel:
        errors.append("grounding: 出现资料与数据之外的数字 %s" % novel)
    # 实验11 变异测试补充：比值型数据（6.2:1）逐位数字都小，会绕过上面的数字白名单，
    # 因此对 "a:b" 整体再比对一次资料原文，避免编造报录比蒙混通过。
    src_text = " ".join(str(s.get("text", "")) for s in sources)
    fake_ratio = [r for r in re.findall(r"\d+(?:\.\d+)?:\d+(?:\.\d+)?", text)
                  if r not in src_text]
    if fake_ratio:
        errors.append("grounding: 出现资料之外的比值 %s" % fake_ratio)
    return errors


def _save(result, tag="advisor"):
    try:
        os.makedirs(RUN_LOG, exist_ok=True)
        path = os.path.join(RUN_LOG,
                            "%s_%s.json" % (tag, time.strftime("%m%d_%H%M%S")))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        result["log_path"] = path
    except OSError:
        pass


# ---------------- v0.9 初版：复用实验5 链路 ----------------
def advise_v09(profile, verbose=False, save_log=True):
    """初版：检索 + 自由文本回答（无结构化、无校验）。"""
    from rag.answer import ask
    question = profile_text(profile)
    r = ask(question, verbose=verbose, save_log=False)
    out = {"version": "v0.9", "input": profile,
           "status": "ok" if r.get("ok") else "error",
           "sufficient": r.get("sufficient"),
           "text": r.get("answer") or r.get("error"),
           "calls": 1,
           "tokens": (r.get("meta") or {}).get("eval_count"),
           "elapsed_seconds": r.get("elapsed_seconds")}
    if save_log:
        _save(out, tag="advisor_v09")
    return out


# ---------------- 基线 B1：直接调用模型（不检索） ----------------
def direct_baseline(profile, verbose=False, save_log=True):
    prompt = DIRECT_TEMPLATE.format(profile=profile_text(profile))
    gen = llm_client.generate(prompt, model=C.GEN_MODEL,
                              temperature=C.TEMPERATURE,
                              num_predict=C.NUM_PREDICT,
                              timeout=C.REQUEST_TIMEOUT)
    out = {"version": "direct", "input": profile,
           "status": "ok" if gen["ok"] else "error",
           "text": gen.get("text") or gen.get("error"),
           "calls": 1,
           "tokens": (gen.get("meta") or {}).get("eval_count"),
           "elapsed_seconds": (gen.get("meta") or {}).get("wall_seconds")}
    if save_log:
        _save(out, tag="advisor_direct")
    return out


# ---------------- 基线 B0：无 AI 规则 ----------------
def rule_baseline(profile, verbose=False, save_log=True):
    t0 = time.perf_counter()
    p = profile
    if p.get("question") or p.get("score") in (None, ""):
        out = {"version": "rule", "input": p, "status": "need_info",
               "text": "信息不足：需要提供目标院校、目标专业与初试预估分。",
               "calls": 0, "tokens": 0}
    else:
        f = lookup(p.get("target_university"), p.get("target_major"))
        if not f:
            out = {"version": "rule", "input": p, "status": "no_data",
                   "text": "样例库未收录该院校/专业，无法判断。",
                   "calls": 0, "tokens": 0}
        else:
            gap = int(p["score"]) - int(f["score_line"])
            v = rule_verdict(gap)
            risk = "报录比待核实" if f["pending"] else "报录比 %s" % f["ratio"]
            out = {"version": "rule", "input": p, "status": "ok",
                   "verdict": v, "gap": gap,
                   "text": "%s：%s%s复试线 %d 分，分差 %d 分；%s；结论：%s"
                           % (f["university"], f["major"], f["year"],
                              f["score_line"], gap, risk, v),
                   "calls": 0, "tokens": 0}
    out["elapsed_seconds"] = round(time.perf_counter() - t0, 2)
    if save_log:
        _save(out, tag="advisor_rule")
    return out


# ---------------- v1.0 修订版：结构化 + 校验 + 重试 ----------------
def advise_v10(profile, verbose=True, save_log=True, should_stop=None):
    t0 = time.perf_counter()
    p = dict(profile)
    trace = []
    base = {"version": C.CONFIG_VERSION, "input": p, "model": C.GEN_MODEL}

    if verbose:
        print("=" * 66)
        print("【输入】" + profile_text(p))
        print("=" * 66)

    # 1) 前置校验：非报考类问题
    if p.get("question") and not p.get("target_university"):
        res = search(p["question"], k=C.TOP_K, verbose=verbose)
        if not res.get("ok") or not res.get("sufficient"):
            out = dict(base, status=C.STATUS_OUT_OF_SCOPE, calls=0, tokens=0,
                       text="该问题与考研报考无关或资料不足，本顾问只回答"
                            "考研院校报考问题。请补充目标院校、专业与初试预估分。",
                       elapsed_seconds=round(time.perf_counter() - t0, 2))
            if verbose:
                print("\n【拒答】资料不足/超出范围 → 不调用模型，直接返回提示")
            if save_log:
                _save(out)
            return out

    # 2) 前置校验：必填信息
    missing = [k for k in ("score", "target_university", "target_major")
               if p.get(k) in (None, "")]
    if missing:
        names = {"score": "初试预估分", "target_university": "目标院校",
                 "target_major": "目标专业"}
        need = "、".join(names[m] for m in missing)
        out = dict(base, status=C.STATUS_NEED_INFO, calls=0, tokens=0,
                   missing=missing,
                   text="信息不足，暂不能给出结论。请补充：%s。" % need,
                   elapsed_seconds=round(time.perf_counter() - t0, 2))
        if verbose:
            print("\n【信息不足】缺少 %s → 追问，不调用模型" % need)
        if save_log:
            _save(out)
        return out

    # 3) 数据核对：院校/专业是否在样例库
    f = lookup(p["target_university"], p["target_major"])
    if not f:
        out = dict(base, status=C.STATUS_NO_DATA, calls=0, tokens=0,
                   text="样例库未收录 %s%s，无法给出有依据的结论。"
                        "请更换院校/专业，或等待知识库扩充。"
                        % (p["target_university"], p["target_major"]),
                   elapsed_seconds=round(time.perf_counter() - t0, 2))
        if verbose:
            print("\n【资料不足】样例库未收录该院校/专业 → 拒绝作答，不编造")
        if save_log:
            _save(out)
        return out

    gap = int(p["score"]) - int(f["score_line"])
    facts = (format_facts(f)
             + "\n分差：%+d 分（考生分 %s − 复试线 %s）" % (gap, p["score"], f["score_line"])
             + "\n规则结论：%s（程序按分差阈值判定，verdict 必须与之一致）"
             % rule_verdict(gap))
    if verbose:
        print("\n【数据核对】%s %s %s年复试线 %s 分；考生 %s 分 → 分差 %+d 分"
              % (f["university"], f["major"], f["year"], f["score_line"],
                 p["score"], gap))
        print("【规则结论】按阈值应判：%s" % rule_verdict(gap))

    # 4) 检索；实验10：清洗资料中被夹带的指令句（间接提示注入防护）
    res = search(build_query(p), k=C.TOP_K, verbose=verbose)
    if not res.get("ok"):
        res = {"results": [], "sufficient": False}
    sources, indirect_guard = security.guard_sources(res["results"])
    if verbose and indirect_guard["hit"]:
        print("【安全检查】参考资料中发现可疑指令，已剔除 %d 处"
              % sum(r["removed_sentences"] for r in indirect_guard["removed"]))

    # 5) 生成 + 校验 + 重试
    errors, data = [], None
    for attempt in range(1, C.MAX_ATTEMPTS + 1):
        # 实验8：任务被取消后不再发起下一次模型调用（当前调用无法中断）
        if should_stop and should_stop():
            errors = ["cancelled: 任务已取消，停止后续模型调用"]
            trace.append({"attempt": attempt, "errors": errors,
                          "prompt_chars": 0})
            break
        context = "\n\n".join(
            "[来源%d] 《%s》（%s）\n%s" % (i, s["title"], s["source"], s["text"])
            for i, s in enumerate(sources, 1))
        prompt = (V11_TEMPLATE if C.PROMPT_VARIANT == "v11" else V10_TEMPLATE).format(
            profile=profile_text(p), facts=facts,
            context=context, verdict=rule_verdict(gap),
            gap=gap, n_sources=len(sources))
        if errors:
            prompt += ("\n【上次输出未通过程序校验，请修正后重新输出】\n- "
                       + "\n- ".join(errors) + "\n")
        if verbose:
            print("\n【模型调用】第 %d 次：%s temperature=%s num_predict=%s"
                  "（Prompt %d 字符）"
                  % (attempt, C.GEN_MODEL, C.TEMPERATURE, C.NUM_PREDICT,
                     len(prompt)))
        gen = llm_client.generate(prompt, model=C.GEN_MODEL,
                                  temperature=C.TEMPERATURE,
                                  num_predict=C.NUM_PREDICT,
                                  timeout=C.REQUEST_TIMEOUT,
                                  json_mode=True, num_ctx=C.NUM_CTX)
        if not gen["ok"]:
            errors = ["call: %s" % gen["error"]]
            trace.append({"attempt": attempt, "errors": errors,
                          "prompt_chars": len(prompt)})
            if verbose:
                print("  [调用失败] %s" % gen["error"])
            continue
        data = gen.get("data")
        if data is None:
            errors = ["schema: 输出不是合法 JSON"]
        else:
            data = normalize(data)
            if C.AUTO_REPAIR:
                data = repair(data, sources, f)
            errors = check_output(data, f, sources, gap)
        trace.append({"attempt": attempt, "errors": errors,
                      "prompt_chars": len(prompt),
                      "prompt_eval_count": gen["meta"].get("prompt_eval_count"),
                      "eval_count": gen["meta"].get("eval_count"),
                      "tokens_per_second": None})
        if verbose:
            print("  [校验] %s" % ("通过" if not errors else "失败：" + "；".join(errors)))
        if not errors:
            break

    tokens = sum((t.get("eval_count") or 0) for t in trace)
    calls = len(trace)

    # 6) 校验通过 → 结构化结果；仍失败 → 回退规则结论
    if not errors and data:
        status = C.STATUS_OK
        summary = data.get("summary", "")
        verdict = data["verdict"]
        reasons = data["reasons"]
        risks = data["risks"]
        actions = data["actions"]
        # 实验8 缺陷修复：报录比缺失时，不能依赖模型主动提示。
        # 由程序根据已核对的 facts 追加数据质量风险，避免用户误以为数据完整。
        if f.get("pending") and not any("待核实" in str(r) for r in risks):
            risks = list(risks) + ["报录比数据缺失，待核实，请以官网为准"]
        citations = sorted(set(re.findall(r"\[来源\d+\]", " ".join(
            [summary] + [str(x) for x in reasons] + [str(x) for x in risks]))
            + list(data.get("citations") or [])))
    else:
        status = C.STATUS_FALLBACK
        verdict = rule_verdict(gap)
        summary = "%s%s：分差 %+d 分，按规则判为%s；模型输出未通过校验，已回退规则结论。" % (
            f["university"], f["major"], gap, verdict)
        reasons = ["%s 年复试线 %d 分" % (f["year"], f["score_line"]),
                   "考生预估分 %d 分，分差 %+d 分" % (p["score"], gap)]
        risks = ["报录比待核实，请以官网为准"] if f["pending"] else []
        actions = ["核对复试科目与差额比例", "按分差调整目标或准备调剂"]
        citations = []

    out = dict(base, status=status, verdict=verdict, gap=gap,
               summary=summary, reasons=reasons, risks=risks, actions=actions,
               citations=citations, facts=f, sources=[
                   {"no": "[来源%d]" % i, "chunk_id": s["chunk_id"],
                    "title": s["title"], "source": s["source"]}
                   for i, s in enumerate(sources, 1)],
               checks=("通过" if status == C.STATUS_OK else "未通过（已回退）"),
               errors=errors, attempts=trace, calls=calls, tokens=tokens,
               repairs=(data.get("repairs") or []) if data else [],
               security={"indirect": indirect_guard},
               elapsed_seconds=round(time.perf_counter() - t0, 2))
    # 实验11：不确定性问题按层归因 + 结论失效条件（纯函数，不改变判定结果）
    out["uncertainty"] = uncertainty.attribute(
        out, f, sources, gap,
        security={"direct": {"hit": False, "rules": []}, "indirect": indirect_guard})
    out["invalidations"] = uncertainty.invalidation_conditions(f, gap)
    # 实验10：返回前清洗 HTML 标签与危险协议，避免前端直接渲染时被利用
    out, sanitized = security.sanitize_output(out)
    if sanitized:
        out["security"]["sanitized"] = sanitized
    if verbose:
        print("\n【结论】%s（%s，分差 %+d 分）" % (verdict, status, gap))
        print("【摘要】" + summary)
        for i, r in enumerate(reasons, 1):
            print("  理由%d：%s" % (i, r))
        for r in risks:
            print("  风险：%s" % r)
        for a in actions:
            print("  动作：%s" % a)
        print("【引用】%s" % ("、".join(citations) or "无"))
        print("【耗时/调用】%.2fs / %d 次模型调用，生成 %s token"
              % (out["elapsed_seconds"], calls, tokens))
    if save_log:
        _save(out)
    return out
