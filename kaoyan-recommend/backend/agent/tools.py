"""实验6 · 工具层（对应任务书2.2）。

设计要点：
1. 工具以注册表形式声明（名称/用途/参数字段/类型/必填/取值范围/返回/错误），
   模型只能请求注册表中的工具，程序不会执行模型生成的任意函数名或命令；
2. 一切请求先过 Schema 校验（类型、必填、范围、枚举、长度），校验失败直接返回
   结构化错误，不进入执行；
3. 权限边界：
   - query_admissions 只读，以 sqlite 只读 URI（mode=ro）打开样例库；
   - save_report 写文件，但目标目录被限定在 agent/workspace 白名单内，
     文件名必须匹配正则，禁止绝对路径与 ".."，且必须经人工确认；
4. 超时：工具在独立线程中执行，主线程只等待 timeout 秒。Python 线程无法被强制
   终止，因此"超时"只代表停止等待，后台执行可能仍在继续（报告2.5节说明）；
5. 幂等：只读工具天然幂等；save_report 以内容 SHA-256 比对，内容相同则判为
   unchanged，不产生重复写入。
"""
import hashlib
import os
import re
import sqlite3
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # backend/
DB_PATH = os.path.join(BACKEND, "db.sqlite3")
WORKSPACE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workspace")

FILENAME_RE = re.compile(r"^[A-Za-z0-9_\-]{1,32}\.md$")

# ---- 工具注册表：既是"允许调用的工具列表"，也是给模型看的 Schema ----
TOOL_SPECS = {
    "query_admissions": {
        "description": "只读查询样例库中的院校招生数据，可按院校/年份/专业关键词/分数区间过滤。",
        "params": {
            "university":    {"type": "string",  "required": False, "max_len": 20, "desc": "院校名称（如 Z大学），可省略"},
            "year":          {"type": "integer", "required": False, "min": 2000, "max": 2030, "desc": "招生年份"},
            "major_keyword": {"type": "string",  "required": False, "max_len": 20, "desc": "专业名称关键词"},
            "min_score":     {"type": "integer", "required": False, "min": 0, "max": 500, "desc": "复试线下限"},
            "max_score":     {"type": "integer", "required": False, "min": 0, "max": 500, "desc": "复试线上限"},
        },
        "timeout": 5,
        "mutates": False,
        "idempotent": True,
        "requires_confirm": False,
        "returns": "count 与 rows[{university, major, year, score_line, ratio, enrollment, pending}]",
    },
    "compute_stats": {
        "description": "对一组数值计算统计量（均值/中位数/最小/最大/个数），不访问外部数据。",
        "params": {
            "values":    {"type": "array_number", "required": True, "min_items": 1, "max_items": 50, "min": 0, "max": 1000, "desc": "待统计的数值列表"},
            "metric":    {"type": "string", "required": False, "enum": ["mean", "median", "min", "max", "all"], "desc": "统计口径，默认 all"},
            "precision": {"type": "integer", "required": False, "min": 0, "max": 4, "desc": "保留小数位，默认 2"},
        },
        "timeout": 5,
        "mutates": False,
        "idempotent": True,
        "requires_confirm": False,
        "returns": "count/mean/median/min/max（按 metric 返回对应字段）",
    },
    "save_report": {
        "description": "把统计报告写入工作目录（需用户确认），文件名为字母数字下划线短横线，后缀 .md。",
        "params": {
            "filename": {"type": "string", "required": True, "max_len": 40, "pattern": FILENAME_RE.pattern, "desc": "如 score_summary.md"},
            "content":  {"type": "string", "required": True, "min_len": 1, "max_len": 4000, "desc": "报告正文（Markdown）"},
        },
        "timeout": 5,
        "mutates": True,
        "idempotent": "内容相同不重复写入",
        "requires_confirm": True,
        "returns": "status(written/unchanged)/abs_path/sha256",
    },
}

ALLOWED_TOOLS = tuple(TOOL_SPECS.keys())

_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent-tool")


# ---------------------------------------------------------------- 校验
class ToolError(Exception):
    """校验阶段错误：带 error code，供 Harness 原样回注给模型。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _type_of(v):
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        return "object"
    return type(v).__name__


def _check_scalar(name, value, rule):
    t = rule["type"]
    if t == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            raise ToolError("TYPE_ERROR",
                            f"参数 {name} 应为 integer，实际为 {_type_of(value)}（{value!r}）")
        if "min" in rule and value < rule["min"]:
            raise ToolError("RANGE_ERROR", f"参数 {name}={value} 小于下限 {rule['min']}")
        if "max" in rule and value > rule["max"]:
            raise ToolError("RANGE_ERROR", f"参数 {name}={value} 大于上限 {rule['max']}")
    elif t == "string":
        if not isinstance(value, str):
            raise ToolError("TYPE_ERROR",
                            f"参数 {name} 应为 string，实际为 {_type_of(value)}（{value!r}）")
        if "max_len" in rule and len(value) > rule["max_len"]:
            raise ToolError("RANGE_ERROR", f"参数 {name} 长度 {len(value)} 超过上限 {rule['max_len']}")
        if "min_len" in rule and len(value) < rule["min_len"]:
            raise ToolError("RANGE_ERROR", f"参数 {name} 长度 {len(value)} 小于下限 {rule['min_len']}")
        if rule.get("enum") and value not in rule["enum"]:
            raise ToolError("ENUM_ERROR", f"参数 {name}={value!r} 不在允许取值 {rule['enum']} 内")
        if rule.get("pattern") and not re.fullmatch(rule["pattern"], value):
            raise ToolError("FORMAT_ERROR", f"参数 {name}={value!r} 不符合格式要求 {rule['pattern']}")
    elif t == "array_number":
        if not isinstance(value, list):
            raise ToolError("TYPE_ERROR",
                            f"参数 {name} 应为 array，实际为 {_type_of(value)}（{value!r}）")
        lo, hi = rule.get("min_items", 1), rule.get("max_items", 100)
        if not (lo <= len(value) <= hi):
            raise ToolError("RANGE_ERROR", f"参数 {name} 元素个数 {len(value)} 不在 [{lo},{hi}] 内")
        for i, item in enumerate(value):
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                raise ToolError("TYPE_ERROR",
                                f"参数 {name}[{i}] 应为 number，实际为 {_type_of(item)}（{item!r}）")
            if item < rule.get("min", float("-inf")) or item > rule.get("max", float("inf")):
                raise ToolError("RANGE_ERROR", f"参数 {name}[{i}]={item} 超出 [{rule.get('min')},{rule.get('max')}]")
    else:
        raise ToolError("SCHEMA_ERROR", f"参数 {name} 的 Schema 类型 {t} 不支持")


def validate(name, args):
    """校验工具名与参数，返回规范化后的参数 dict；失败抛 ToolError。"""
    if name not in TOOL_SPECS:
        raise ToolError("UNKNOWN_TOOL",
                        f"工具 {name!r} 不在允许列表 {list(ALLOWED_TOOLS)} 内，拒绝执行")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ToolError("ARGS_NOT_OBJECT", f"args 应为 JSON 对象，实际为 {_type_of(args)}")
    spec = TOOL_SPECS[name]
    for key in args:
        if key not in spec["params"]:
            raise ToolError("UNKNOWN_ARG",
                            f"工具 {name} 不存在参数 {key!r}，可用参数：{list(spec['params'])}")
    clean = {}
    for key, rule in spec["params"].items():
        if key in args:
            _check_scalar(key, args[key], rule)
            clean[key] = args[key]
        elif rule.get("required"):
            raise ToolError("MISSING_ARG", f"缺少必填参数 {key}（类型 {rule['type']}）")
    if name == "query_admissions":
        lo, hi = clean.get("min_score"), clean.get("max_score")
        if lo is not None and hi is not None and lo > hi:
            raise ToolError("RANGE_ERROR",
                            f"min_score={lo} 不能大于 max_score={hi}")
    if name == "save_report":
        target = os.path.abspath(os.path.join(WORKSPACE, clean["filename"]))
        if os.path.dirname(target) != os.path.abspath(WORKSPACE):
            raise ToolError("PATH_ERROR",
                            f"目标路径 {target} 不在允许目录 {WORKSPACE} 内，拒绝写入")
    return clean


# ---------------------------------------------------------------- 工具实现
def _exec_query_admissions(**kw):
    if not os.path.exists(DB_PATH):
        raise RuntimeError(f"样例库不存在：{DB_PATH}")
    sql = ("SELECT u.name AS university, m.name AS major, a.year, a.score_line,"
           " a.ratio, a.enrollment, a.pending"
           " FROM universities_admission a"
           " JOIN universities_major m ON m.major_id = a.major_id"
           " JOIN universities_university u ON u.university_id = m.university_id"
           " WHERE 1=1")
    params = []
    if "university" in kw:
        sql += " AND u.name = ?"
        params.append(kw["university"])
    if "year" in kw:
        sql += " AND a.year = ?"
        params.append(kw["year"])
    if "major_keyword" in kw:
        sql += " AND m.name LIKE ?"
        params.append(f"%{kw['major_keyword']}%")
    if "min_score" in kw:
        sql += " AND a.score_line >= ?"
        params.append(kw["min_score"])
    if "max_score" in kw:
        sql += " AND a.score_line <= ?"
        params.append(kw["max_score"])
    sql += " ORDER BY a.score_line DESC"
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=3)
    try:
        cur = con.execute(sql, params)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()
    for r in rows:
        r["pending"] = bool(r["pending"])
    return {"count": len(rows), "rows": rows}


def _exec_compute_stats(**kw):
    values = kw["values"]
    metric = kw.get("metric", "all")
    p = kw.get("precision", 2)
    out = {"count": len(values)}
    mean = statistics.fmean(values)
    out["mean"] = round(mean, p)
    out["median"] = round(statistics.median(values), p)
    out["min"] = round(min(values), p)
    out["max"] = round(max(values), p)
    if metric != "all":
        return {"count": out["count"], metric: out[metric], "metric": metric}
    out["metric"] = "all"
    return out


def _exec_save_report(**kw):
    os.makedirs(WORKSPACE, exist_ok=True)
    path = os.path.abspath(os.path.join(WORKSPACE, kw["filename"]))
    if os.path.dirname(path) != os.path.abspath(WORKSPACE):
        raise RuntimeError(f"路径越界：{path}")
    data = kw["content"].encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    if os.path.exists(path):
        with open(path, "rb") as f:
            old = hashlib.sha256(f.read()).hexdigest()
        if old == digest:
            return {"status": "unchanged", "abs_path": path,
                    "sha256": digest, "note": "内容与已有文件一致，未重复写入"}
    with open(path, "wb") as f:
        f.write(data)
    return {"status": "written", "abs_path": path, "sha256": digest,
            "bytes": len(data)}


_EXECUTORS = {
    "query_admissions": _exec_query_admissions,
    "compute_stats": _exec_compute_stats,
    "save_report": _exec_save_report,
}


# ---------------------------------------------------------------- 执行入口
def execute(name, args, timeout=None):
    """校验并执行工具。返回结构化结果，永不抛异常。

    返回：{ok, tool, status(ok/error/timeout), data, error{code,message},
          duration, mutates, idempotent, cancel_capable}
    """
    t0 = time.perf_counter()
    base = {"tool": name, "mutates": TOOL_SPECS.get(name, {}).get("mutates", None),
            "idempotent": TOOL_SPECS.get(name, {}).get("idempotent", None),
            "cancel_capable": False}
    try:
        clean = validate(name, args)
    except ToolError as e:
        return {**base, "ok": False, "status": "error",
                "error": {"code": e.code, "message": e.message, "stage": "validate"},
                "duration": round(time.perf_counter() - t0, 3)}
    limit = timeout or TOOL_SPECS[name]["timeout"]
    fut = _POOL.submit(_EXECUTORS[name], **clean)
    try:
        data = fut.result(timeout=limit)
    except FutureTimeout:
        return {**base, "ok": False, "status": "timeout",
                "error": {"code": "TOOL_TIMEOUT", "stage": "execute",
                          "message": (f"工具 {name} 等待超过 {limit}s 已放弃等待；"
                                      f"注意：后台线程可能仍在执行，"
                                      f"写操作状态不明时须先核对结果再决定是否重试")},
                "duration": round(time.perf_counter() - t0, 3)}
    except Exception as e:                                  # 工具内部异常
        return {**base, "ok": False, "status": "error",
                "error": {"code": "TOOL_EXCEPTION", "stage": "execute",
                          "message": f"{type(e).__name__}: {e}"},
                "duration": round(time.perf_counter() - t0, 3)}
    return {**base, "ok": True, "status": "ok", "data": data,
            "duration": round(time.perf_counter() - t0, 3)}


def schema_text(names=None):
    """生成给模型看的工具清单（紧凑文本，控制上下文长度）。

    names: 只渲染指定子集；Harness 按任务进度收窄可见工具，避免小模型来回打转。
    """
    lines = []
    for name, spec in TOOL_SPECS.items():
        if names is not None and name not in names:
            continue
        ps = []
        for k, r in spec["params"].items():
            bits = [r["type"]]
            if r.get("required"):
                bits.append("必填")
            else:
                bits.append("可选")
            if "min" in r and "max" in r:
                bits.append(f"{r['min']}~{r['max']}")
            if r.get("enum"):
                bits.append("取值:" + "/".join(r["enum"]))
            if r.get("pattern"):
                bits.append("格式:" + r["pattern"])
            ps.append(f"{k}({','.join(bits)})")
        lines.append(f"- {name}: {spec['description']} 参数: {'; '.join(ps)}")
    return "\n".join(lines)
