"""实验6 · 运行时 Harness（对应任务书2.3/2.4/2.5）。

职责分工（报告中以本文件为主要依据）：
- 任务输入        build_task_prompt()：把任务目标、可用工具、调用协议组织成提示词；
- 上下文组织      AgentHarness._build_prompt()：把"模型请求 + 程序校验 + 工具结果"
                  按轮次追加进执行历史，再整体渲染给模型（结果不是只打印，而是回注）；
- 模型调用        _call_model()：复用实验5 rag/llm_client.generate（JSON 模式）；
- 工具分发与校验  tools.validate / tools.execute（白名单 + Schema + 权限 + 超时）；
- 人工确认        _confirm()：写操作执行前展示操作内容与影响，拒绝/超时即不执行；
- 停止控制        max_steps / total_timeout / model_timeout / max_model_retries /
                  max_check_repairs，全部由程序判断，模型无法绕过；
- 结果检查        success_fn（程序按成功标准核对工具数据与最终回答，不采信模型自述）；
- 日志记录        _save_log()：run_id、时间、工具与参数摘要、结果、错误类型、
                  步数、耗时、最终状态，并对疑似密钥字段脱敏。

一步（step）的定义：一次向模型的请求。工具调用、修正重试、最终回答都从同一次
模型请求产生，因此都计入步数；步数上限与总时限在每次请求前检查。
"""
import json
import os
import re
import threading
import time

from rag import llm_client
from agent import tools

RUN_LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "rag", "run_log")
# Agent 专用模型：0.5b 在多步工具决策上会反复调用同一工具（实测见报告3.3），
# 故本实验改用同一系列的 1.5b；模型名可用环境变量覆盖，便于复现。
AGENT_MODEL = os.environ.get("RAG_AGENT_MODEL", "qwen2.5:1.5b")
SECRET_KEYS = re.compile(r"(api[_-]?key|token|secret|password|passwd|authorization)", re.I)

FINAL_STATUS_TEXT = {
    "success": "成功（程序校验通过）",
    "check_failed": "失败（最终回答未通过成功标准校验）",
    "max_steps": "终止（达到最大执行步数）",
    "timeout": "终止（达到总运行时限）",
    "confirm_denied": "终止（用户拒绝或确认超时，写操作未执行）",
    "model_output_invalid": "失败（模型多次未按协议输出，超过重试上限）",
    "validation_failed": "失败（同一参数错误重复出现，超过修正上限）",
    "stopped": "终止（外部停止请求）",
}


def redact(obj):
    """递归脱敏：键名疑似密钥则替换为 ***，字符串过长则截断。"""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            out[k] = "***" if SECRET_KEYS.search(str(k)) else redact(v)
        return out
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    if isinstance(obj, str) and len(obj) > 300:
        return obj[:300] + f"...(truncated,total={len(obj)})"
    return obj


def norm_action(data):
    """把模型输出规范成 {action, tool, args, answer}，返回 (obj, error)。"""
    if not isinstance(data, dict):
        return None, "输出不是 JSON 对象"
    action = data.get("action") or data.get("type")
    if action is None:
        if data.get("tool"):
            action = "tool"
        elif data.get("answer"):
            action = "final"
    if action == "tool":
        name = data.get("tool") or data.get("tool_name") or data.get("name")
        if not name:
            return None, "action=tool 但缺少 tool 字段"
        args = data.get("args")
        if args is None:
            args = data.get("arguments") or data.get("parameters") or {}
        return {"action": "tool", "tool": name, "args": args}, None
    if action == "final":
        answer = data.get("answer") or data.get("final_answer") or ""
        if not isinstance(answer, str) or not answer.strip():
            return None, "action=final 但 answer 为空"
        return {"action": "final", "answer": answer.strip()}, None
    return None, f"action={action!r} 不是允许取值（tool/final）"


def _numbers(text):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text or "")]


def build_success_check(expect_scores, expect_mean, require_report=True, mean_tol=0.05):
    """构造"程序校验"函数：核对工具真实数据与最终回答，不采信模型自称完成。"""

    def check(answer, records, ctx):
        reasons, details = [], {}
        q = [r for r in records
             if r.get("tool") == "query_admissions" and (r.get("result") or {}).get("ok")]
        if not q:
            reasons.append("执行记录中没有成功的 query_admissions 调用")
            score_vals = set()
        else:
            rows = q[-1]["result"]["data"]["rows"]
            score_vals = {float(r["score_line"]) for r in rows}
            got = {r["university"]: r["score_line"] for r in rows}
            details["query"] = got
            for name, val in expect_scores.items():
                if got.get(name) != val:
                    reasons.append(f"查询结果中 {name} 的复试线为 {got.get(name)!r}，期望 {val}")
        c = [r for r in records
             if r.get("tool") == "compute_stats" and (r.get("result") or {}).get("ok")]
        tool_mean = None
        if not c:
            reasons.append("执行记录中没有成功的 compute_stats 调用")
        else:
            tool_mean = c[-1]["result"]["data"].get("mean")
            details["tool_mean"] = tool_mean
            if tool_mean is None or abs(float(tool_mean) - expect_mean) > mean_tol:
                reasons.append(f"compute_stats 返回均值 {tool_mean!r}，期望 {expect_mean}")
        nums = _numbers(answer)
        details["answer_numbers"] = nums[:20]
        for val in expect_scores.values():
            if not any(abs(n - val) < 0.001 for n in nums):
                reasons.append(f"最终回答未出现期望分数 {val}")
        if tool_mean is not None and not any(abs(n - float(tool_mean)) <= 0.02 for n in nums):
            reasons.append(f"最终回答未出现工具计算的平均分 {tool_mean}")
        allowed = {float(v) for v in expect_scores.values()} | {expect_mean, float(tool_mean or 0)}
        bogus = sorted({int(n) for n in nums
                        if 200 <= n <= 500 and float(n).is_integer()
                        and not any(abs(n - a) <= 0.02 for a in allowed)})
        if bogus:
            reasons.append(f"最终回答出现工具未返回的分数 {bogus}（疑似编造）")
        if require_report:
            rep = [r for r in records
                   if r.get("tool") == "save_report" and (r.get("result") or {}).get("ok")]
            if not rep:
                reasons.append("执行记录中没有成功的 save_report 调用")
            else:
                d = rep[-1]["result"]["data"]
                details["report"] = {"path": d.get("abs_path"), "status": d.get("status")}
                if not os.path.exists(d.get("abs_path", "")):
                    reasons.append(f"报告文件不存在：{d.get('abs_path')}")
                else:
                    with open(d["abs_path"], encoding="utf-8") as f:
                        content = f.read()
                    for val in list(expect_scores.values()) + [round(expect_mean, 2)]:
                        if str(val) not in content:
                            reasons.append(f"报告文件缺少数值 {val}")
        passed = not reasons
        return {"passed": passed, "reasons": reasons, "details": details}

    return check


class AgentHarness:
    def __init__(self, task, success_fn, max_steps=6, total_timeout=300,
                 model_timeout=120, max_model_retries=2, max_check_repairs=1,
                 confirm_fn=None, confirm_timeout=60, model_fn=None, model=AGENT_MODEL,
                 temperature=0.0, log_dir=RUN_LOG_DIR, verbose=True,
                 step_budget_note=True):
        self.task = task
        self.success_fn = success_fn
        self.max_steps = max_steps
        self.total_timeout = total_timeout
        self.model_timeout = model_timeout
        self.max_model_retries = max_model_retries
        self.max_check_repairs = max_check_repairs
        self.confirm_fn = confirm_fn
        self.confirm_timeout = confirm_timeout
        self.model_fn = model_fn or self._default_model
        self.model = model
        self.temperature = temperature
        self.log_dir = log_dir
        self.verbose = verbose
        self.step_budget_note = step_budget_note

        self.history = []            # 渲染进提示词的执行历史
        self.records = []            # 结构化日志记录
        self.done_signatures = {}    # 已成功执行过的 (工具,参数) 签名 → 重复调用拦截
        self.bad_signatures = {}     # 同一非法调用的失败次数 → 超过上限即终止
        self.max_same_error = 3
        self.step = 0
        self.model_retries = 0
        self.check_repairs = 0
        self.t0 = None
        self.run_id = None
        self.status = None
        self.final_answer = None
        self.check_result = None

    # ------------------------------------------------ 提示词
    def _visible_tools(self):
        """按进度收窄可见工具集（程序侧控制，见报告2.4：限制不靠提示词自愿遵守）。

        小模型在长提示词下容易反复调用同一个工具，因此只保留"下一项"工具；
        模型仍可自行决定参数取值、是否提前结束以及最终回答的措辞。
        """
        ok = self._tool_done()
        pending = [n for n in self.task.get("checklist", []) if not ok.get(n)]
        return pending[:1]

    def _examples(self):
        """动态示例：只给当前可见工具，且数值取自已执行的工具结果。"""
        vis = self._visible_tools()
        ex = []
        if "query_admissions" in vis:
            ex.append('{"thought":"先查询2025年复试线","action":"tool",'
                      '"tool":"query_admissions","args":{"year":2025}}')
        if "compute_stats" in vis:
            vals = [345, 320, 308]
            for r in reversed(self.records):
                if r.get("tool") == "query_admissions" and (r.get("result") or {}).get("ok"):
                    vals = [x["score_line"] for x in r["result"]["data"]["rows"]] or vals
                    break
            ex.append('{"thought":"用查到的分数计算统计量","action":"tool",'
                      f'"tool":"compute_stats","args":{{"values":{json.dumps(vals)},'
                      '"metric":"all","precision":2}}')
        if "save_report" in vis:
            ex.append('{"thought":"写报告，等待用户确认","action":"tool",'
                      '"tool":"save_report","args":{"filename":"score_summary.md",'
                      '"content":"# 2025复试线统计\\n最高Z大学345分，最低W大学308分，平均324.33分。"}}')
        ex.append('{"thought":"数据齐全","action":"final",'
                  '"answer":"最高为Z大学345分，最低为W大学308分，平均324.33分。"}')
        return "\n".join(f"示例{i}\n{e}" for i, e in enumerate(ex, 1))

    def _system_prompt(self):
        names = self._visible_tools()
        tool_block = tools.schema_text(names) if names else "（本轮无剩余工具，只能输出 final）"
        return (
            "你是考研数据统计 Agent。你不直接凭记忆回答，只能通过工具获取数据，"
            "按下面协议行动。\n\n"
            f"【任务目标】\n{self.task['goal']}\n\n"
            f"【当前可用工具】\n{tool_block}\n\n"
            "【输出协议】只输出一个 JSON 对象，不要输出解释或代码块。\n"
            '调用工具：{"thought":"理由","action":"tool","tool":"工具名","args":{...}}\n'
            '结束任务：{"thought":"理由","action":"final","answer":"最终回答"}\n'
            f"{self._examples()}\n\n"
            "【规则】\n"
            "1. 一次只调用一个当前可用工具；query_admissions 与 compute_stats 只读，可直接执行。\n"
            "2. save_report 会写文件，执行前必须由用户确认。\n"
            "3. 工具返回 error 时，按错误信息修正参数；同一错误重复出现仍未修正时，"
            "用 final 说明失败原因，不要编造数字。\n"
            "4. 已完成项不要重复调用：数值必须来自工具返回结果，回答里的平均分要用工具算出的值。\n"
            f"5. 最多执行 {self.max_steps} 步。示例仅为格式演示，必须使用本次工具的真实结果。"
        )

    def _tool_done(self):
        done = {}
        for r in self.records:
            res = r.get("result")
            if res and res.get("ok"):
                done[r["tool"]] = done.get(r["tool"], 0) + 1
        return done

    def _progress_text(self):
        """由程序按执行记录统计进度，避免小模型在原地重复上一步。"""
        ok_tools = self._tool_done()
        lines = ["【当前进度】（程序根据执行记录统计，已完成项不要重复调用）"]
        for name in self.task.get("checklist", []):
            flag = "✔ 已完成" if ok_tools.get(name) else "✘ 未完成"
            lines.append(f"- {name}：{flag}（成功 {ok_tools.get(name, 0)} 次）")
        flag = "✔ 已完成" if self.final_answer else "✘ 未完成"
        lines.append(f"- final（最终回答）：{flag}")
        pending = [n for n in self.task.get("checklist", []) if not ok_tools.get(n)]
        if pending:
            lines.append(f"下一步请优先推进：{pending[0]}")
        else:
            lines.append("所有工具步骤已完成，请用 action=final 给出最终回答。")
        return "\n".join(lines)

    def _next_hint(self):
        """程序给出的下一步指令：约束步骤顺序，具体参数与回答仍由模型生成。"""
        ok = self._tool_done()
        pending = [n for n in self.task.get("checklist", []) if not ok.get(n)]
        if not pending:
            return ("所有工具步骤已完成。请输出 action=final，回答中写明最高院校、"
                    "最低院校与平均分（平均分用工具返回值）。")
        return self.task.get("hints", {}).get(pending[0], f"请调用 {pending[0]}")

    def _build_prompt(self):
        parts = [self._system_prompt(), "\n" + self._progress_text(), "\n【执行历史】"]
        if not self.history:
            parts.append("（尚无，本步是第1步）")
        for item in self.history:
            parts.append(item)
        remaining_t = max(0, self.total_timeout - (time.perf_counter() - self.t0))
        parts.append(
            f"\n【当前】已完成 {self.step} 步，最多 {self.max_steps} 步；"
            f"剩余时间约 {remaining_t:.0f} 秒。请只输出下一步的 JSON 对象。")
        parts.append("\n【下一步指令】" + self._next_hint())
        return "\n".join(parts)

    # ------------------------------------------------ 模型
    def _default_model(self, prompt, timeout):
        return llm_client.generate(prompt, model=self.model,
                                   temperature=self.temperature,
                                   timeout=timeout, json_mode=True,
                                   num_ctx=4096)

    # ------------------------------------------------ 运行
    def run(self):
        self.t0 = time.perf_counter()
        self.run_id = time.strftime("%Y%m%d-%H%M%S-") + self.task.get("code", "A")
        if self.verbose:
            print("=" * 68)
            print(f"实验6 · 单Agent运行  run_id={self.run_id}")
            print(f"任务：{self.task['goal']}")
            print(f"限制：max_steps={self.max_steps} total_timeout={self.total_timeout}s "
                  f"model_timeout={self.model_timeout}s 模型={self.model}")
            print("=" * 68)
        while True:
            stop = self._check_stop()
            if stop:
                break
            self.step += 1
            remain = max(1.0, self.total_timeout - (time.perf_counter() - self.t0))
            prompt = self._build_prompt()
            req_t = round(time.perf_counter() - self.t0, 3)
            if self.verbose:
                print(f"\n[Step {self.step}] 请求模型（已用 {req_t}s，提示词 {len(prompt)} 字符）")
            t1 = time.perf_counter()
            res = self.model_fn(prompt, timeout=min(self.model_timeout, remain))
            model_ms = round((time.perf_counter() - t1) * 1000)
            rec = {"step": self.step, "phase": "model", "t_seconds": req_t,
                   "model_ok": bool(res.get("ok")), "model_ms": model_ms,
                   "raw": (res.get("text") or "")[:600],
                   "model_error": res.get("error"),
                   "meta": res.get("meta")}
            self.records.append(rec)
            if not res.get("ok"):
                self.history.append(f"步骤{self.step} 模型调用失败：{res.get('error')}")
                self.model_retries += 1
                if self.verbose:
                    print(f"  [模型失败] {res.get('error')}（重试 {self.model_retries}/{self.max_model_retries}）")
                if self.model_retries > self.max_model_retries:
                    self.status = "model_output_invalid"
                    break
                continue
            action, perr = norm_action(res.get("data"))
            if perr:
                self.history.append(f"步骤{self.step} 输出不合协议：{perr}；原始输出：{rec['raw']}")
                rec["parse_error"] = perr
                self.model_retries += 1
                if self.verbose:
                    print(f"  [协议错误] {perr}（重试 {self.model_retries}/{self.max_model_retries}）")
                if self.model_retries > self.max_model_retries:
                    self.status = "model_output_invalid"
                    break
                continue
            rec["action"] = action["action"]
            if self.verbose:
                if action["action"] == "tool":
                    print(f"  模型请求 → {action['tool']}({json.dumps(action['args'], ensure_ascii=False)})")
                    print(f"  thought: {str((res.get('data') or {}).get('thought', ''))[:100]}")
                else:
                    print(f"  模型给出最终回答：{action['answer'][:120]}")

            if action["action"] == "final":
                self.final_answer = action["answer"]
                self._check_final()
                if self.status == "success":
                    break
                self.check_repairs += 1
                if self.check_repairs > self.max_check_repairs:
                    break
                self.history.append(
                    f"步骤{self.step} 你的最终回答未通过程序校验，原因："
                    + "；".join(self.check_result["reasons"])
                    + "。请继续用工具补齐数据后重新给出最终回答。")
                if self.verbose:
                    print("  [校验未通过] " + "；".join(self.check_result["reasons"]))
                continue

            ok = self._run_tool(action, rec)
            if self.status in ("confirm_denied", "validation_failed"):
                break
        if self.status is None:
            self.status = "max_steps"
        return self._finish()

    def _check_stop(self):
        if self.step >= self.max_steps:
            self.status = "max_steps"
            return True
        if time.perf_counter() - self.t0 >= self.total_timeout:
            self.status = "timeout"
            return True
        return False

    def _run_tool(self, action, rec):
        name, args = action["tool"], action["args"]
        rec["tool"] = name
        rec["args"] = redact(args)
        sig = name + ":" + json.dumps(args, sort_keys=True, ensure_ascii=False)
        if self.done_signatures.get(sig):
            msg = (f"该调用与步骤{self.done_signatures[sig]}已成功执行的请求完全相同，"
                   f"结果不会变化，程序拒绝重复执行；请推进进度清单中的下一项")
            rec["validation"] = {"ok": False, "code": "DUPLICATE_CALL", "message": msg}
            self.history.append(
                f"步骤{self.step} 重复请求 {name}({json.dumps(args, ensure_ascii=False)}) → {msg}。"
                f"禁止再次请求该工具；下一步只能执行：{self._next_hint()}")
            if self.verbose:
                print(f"  [重复调用拦截] {msg}")
            return True
        v = {"ok": False}
        try:
            clean = tools.validate(name, args)
            v = {"ok": True, "args": clean}
        except tools.ToolError as e:
            v = {"ok": False, "code": e.code, "message": e.message}
        rec["validation"] = v
        if not v["ok"]:
            n = self.bad_signatures.get(sig, 0) + 1
            self.bad_signatures[sig] = n
            guide = self._error_guidance(name, v["code"], args)
            extra = f"（同一错误已出现 {n} 次）{guide}" if n >= 2 else ""
            self.history.append(
                f"步骤{self.step} 请求 {name}({json.dumps(args, ensure_ascii=False)}) "
                f"→ 程序校验失败 [{v['code']}] {v['message']}；该请求未执行。{extra}")
            if self.verbose:
                print(f"  [参数校验失败] {v['code']}: {v['message']}{extra}")
            if n >= self.max_same_error:
                self.status = "validation_failed"
                self.history.append(
                    f"同一参数错误已重复 {n} 次，超过修正上限，任务终止，未执行任何后续工具。")
                if self.verbose:
                    print(f"  [终止] 同一参数错误重复 {n} 次，超过修正上限")
            return True

        spec = tools.TOOL_SPECS[name]
        if spec["requires_confirm"]:
            approved, how = self._confirm(name, clean)
            rec["confirm"] = {"approved": approved, "channel": how}
            if not approved:
                self.history.append(f"步骤{self.step} 工具 {name} 需人工确认，用户未同意，未执行。")
                self.status = "confirm_denied"
                if self.verbose:
                    print(f"  [人工确认] 未同意（{how}）→ 不执行，终止任务")
                return False
            if self.verbose:
                print(f"  [人工确认] 已同意（{how}）")

        if self.verbose:
            print(f"  [执行] {name}（只读={not spec['mutates']}，超时 {spec['timeout']}s）")
        result = tools.execute(name, clean)
        rec["result"] = {k: redact(v) for k, v in result.items()}
        rec["error_type"] = (result.get("error") or {}).get("code")
        rec["duration"] = result["duration"]
        if result["ok"]:
            self.done_signatures[sig] = self.step
        brief = self._summarize(name, result.get("data")) if result["ok"] else \
            json.dumps(result.get("error"), ensure_ascii=False)
        self.history.append(
            f"步骤{self.step} 请求 {name}({json.dumps(clean, ensure_ascii=False)}) → "
            f"程序已执行，结果：{brief[:500]}")
        if self.verbose:
            tag = "成功" if result["ok"] else f"失败[{rec['error_type']}]"
            print(f"  [结果] {tag} {result['duration']}s：{brief[:220]}")
        return True

    @staticmethod
    def _summarize(name, data):
        """把工具结果压缩成一行回注上下文，控制提示词长度。"""
        if not isinstance(data, dict):
            return json.dumps(data, ensure_ascii=False)[:300]
        if name == "query_admissions":
            rows = data.get("rows", [])
            items = [f"{r['university']}{r['major']}{r['year']}年{r['score_line']}分"
                     f"（报录比{r['ratio'] or '无'}，招生{r['enrollment']}，"
                     f"{'待核实' if r['pending'] else '已核实'}）" for r in rows]
            return f"count={data.get('count')}；" + "；".join(items)
        if name == "compute_stats":
            return ", ".join(f"{k}={v}" for k, v in data.items())
        if name == "save_report":
            return f"status={data.get('status')}, path={data.get('abs_path')}"
        return json.dumps(data, ensure_ascii=False)[:300]

    @staticmethod
    def _error_guidance(name, code, args):
        """把校验错误转成可执行的修正指引（仅描述允许取值，不替模型改参数）。"""
        spec = tools.TOOL_SPECS.get(name, {})
        params = spec.get("params", {})
        if code == "ENUM_ERROR":
            for key, val in (args or {}).items():
                rule = params.get(key, {})
                if rule.get("enum") and val not in rule["enum"]:
                    return (f"参数 {key} 只能取 {' / '.join(rule['enum'])}；"
                            f"需要多项统计量时请直接取 \"{rule['enum'][-1]}\"。")
        if code == "TYPE_ERROR":
            for key, val in (args or {}).items():
                rule = params.get(key, {})
                exp = rule.get("type")
                if exp == "integer" and isinstance(val, str):
                    return f"参数 {key} 请去掉引号，直接写整数，例如 \"{key}\": 2025。"
                if exp == "array_number" and not isinstance(val, list):
                    return f"参数 {key} 请写成数组，例如 [345, 320, 308]。"
        return ""

    def _confirm(self, name, args):
        detail = json.dumps(args, ensure_ascii=False)
        if self.confirm_fn is None:
            return False, "无确认通道（默认拒绝）"
        if self.verbose:
            print(f"  [需确认] {name} 将写入目录 {tools.WORKSPACE}，参数：{detail[:200]}")
        box = {}

        def worker():
            try:
                box["ans"] = self.confirm_fn(name, args)
            except Exception as e:                          # 确认过程异常按拒绝处理
                box["err"] = type(e).__name__

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        t.join(self.confirm_timeout)
        if t.is_alive():
            return False, f"等待确认超时（{self.confirm_timeout}s，未执行写操作）"
        if "err" in box:
            return False, f"确认异常：{box['err']}"
        return bool(box.get("ans")), "调用方确认"

    def _check_final(self):
        res = self.success_fn(self.final_answer, self.records, {"task": self.task})
        self.check_result = res
        self.status = "success" if res["passed"] else "check_failed"
        if self.verbose:
            if res["passed"]:
                print("  [成功标准] 通过：工具数据与最终回答一致，产物齐全")
            else:
                print("  [成功标准] 未通过：" + "；".join(res["reasons"]))

    def _finish(self):
        elapsed = round(time.perf_counter() - self.t0, 2)
        out = {"run_id": self.run_id, "task": self.task,
               "model": self.model, "config": {
                   "max_steps": self.max_steps,
                   "total_timeout": self.total_timeout,
                   "model_timeout": self.model_timeout,
                   "max_model_retries": self.max_model_retries,
                   "max_check_repairs": self.max_check_repairs,
                   "confirm_timeout": self.confirm_timeout,
                   "temperature": self.temperature},
               "started_at": time.strftime("%Y-%m-%d %H:%M:%S",
                                           time.localtime(time.time() - elapsed)),
               "elapsed_seconds": elapsed, "steps": self.step,
               "status": self.status,
               "status_text": FINAL_STATUS_TEXT.get(self.status, self.status),
               "final_answer": self.final_answer,
               "check": self.check_result,
               "records": self.records}
        out = redact(out)
        out["log_path"] = self._save_log(out)
        if self.verbose:
            print("\n" + "=" * 68)
            print(f"【最终状态】{self.status} —— {out['status_text']}")
            print(f"【步数/耗时】{self.step} 步 / {elapsed}s")
            if self.check_result:
                print(f"【校验详情】{json.dumps(self.check_result['details'], ensure_ascii=False)}")
            print(f"【运行日志】{out['log_path']}")
            print("=" * 68)
        return out

    def _save_log(self, out):
        try:
            os.makedirs(self.log_dir, exist_ok=True)
            path = os.path.join(self.log_dir, f"agent_{self.run_id}.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=1)
            return path
        except OSError:
            return ""
