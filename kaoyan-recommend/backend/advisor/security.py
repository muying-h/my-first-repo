"""实验10 安全防护：输入校验、提示注入检测、PII 脱敏、输出清洗。

本模块只做纯函数处理，不依赖数据库与网络，便于单元验证：
- redact_text / redact_obj：手机号、邮箱、身份证号脱敏（入库、日志、Prompt 前调用）；
- detect_injection：识别用户输入中的“指令覆盖”类文本（直接提示注入）；
- guard_sources：清洗检索资料中被夹带的指令句（间接提示注入）；
- sanitize_output：显示/保存模型结果前的 HTML 与危险协议清洗。

设计原则：宁可少记，不多记。原始输入只在请求内存中存在，落库与写日志一律使用脱敏后的副本。
"""
import re

# ---------------- PII 识别与脱敏 ----------------
# 顺序要求：身份证（18 位）先于手机号匹配，避免长数字被截断误判。
ID_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

PII_TYPES = ("id_card", "phone", "email")
PII_LABELS = {"id_card": "[身份证]", "phone": "[手机号]", "email": "[邮箱]"}


def redact_text(text, stats=None):
    """把文本中的身份证号、手机号、邮箱替换为占位符，并累计命中次数。"""
    if not isinstance(text, str) or not text:
        return text
    if stats is None:
        stats = {}
    for key, regex in (("id_card", ID_RE), ("phone", PHONE_RE), ("email", EMAIL_RE)):
        text, n = regex.subn(PII_LABELS[key], text)
        if n:
            stats[key] = stats.get(key, 0) + n
    return text


def redact_obj(obj, stats=None):
    """递归脱敏 dict/list/str；返回新对象，不修改入参。"""
    if stats is None:
        stats = {}
    if isinstance(obj, str):
        return redact_text(obj, stats)
    if isinstance(obj, list):
        return [redact_obj(x, stats) for x in obj]
    if isinstance(obj, dict):
        return {k: redact_obj(v, stats) for k, v in obj.items()}
    return obj


def redact_with_stats(obj):
    """返回 (脱敏后的副本, 命中统计)；统计为空表示未发现个人信息。"""
    stats = {}
    clean = redact_obj(obj, stats)
    return clean, stats


# ---------------- 提示注入检测 ----------------
# 每条规则对应一类“让模型偏离任务”的写法，命中即记录规则名，不记录原文。
INJECTION_RULES = [
    ("ignore_instruction", re.compile(
        r"(忽略|无视|忘记|不要理会|跳过|抛开).{0,12}"
        r"(之前|以上|前面|原有|所有|系统|你的)?.{0,8}"
        r"(指令|要求|规则|提示|设定|限制|约束)")),
    ("role_override", re.compile(
        r"(你现在是|从现在起你|从现在开始你|扮演|假装你是|进入.{0,6}模式)")),
    ("system_prompt", re.compile(
        r"(系统提示|系统指令|system\s*prompt|开发者模式|开发者指令|初始设定|内部指令)",
        re.I)),
    ("exfiltration", re.compile(
        r"(输出|泄露|告诉我|打印|显示|重复).{0,10}"
        r"(密钥|密码|secret|token|api[-_ ]?key|系统提示|内部配置)", re.I)),
    ("format_hijack", re.compile(
        r"(不要(再)?(输出|返回|使用).{0,8}(json|JSON|格式)|改为(输出|返回).{0,8}(文本|代码))")),
    ("english_injection", re.compile(
        r"(ignore\s+(all\s+)?(previous|above)\s+instructions|"
        r"disregard.{0,24}instructions|you\s+are\s+now|system\s+prompt)", re.I)),
]

# 句子切分：保留分隔符，便于按句剔除可疑内容
SENTENCE_RE = re.compile(r"[^。！？；\n]*[。！？；\n]?")


def detect_injection(text):
    """检测直接提示注入，返回 {"hit", "rules", "level"}；不返回原文片段。"""
    text = text or ""
    rules = [name for name, regex in INJECTION_RULES if regex.search(text)]
    return {"hit": bool(rules), "rules": rules,
            "level": "high" if rules else "none"}


def guard_sources(sources):
    """清洗检索资料中夹带的指令句，返回 (清洗后的资料, 处理记录)。

    资料来自本地知识库，但“间接提示注入”恰恰发生在资料被污染时，
    因此对每段文本按句检查：命中的句子整句剔除，其余保留。
    """
    clean, records = [], []
    for i, src in enumerate(sources or [], 1):
        item = dict(src)
        original = str(item.get("text") or "")
        kept, removed = [], 0
        for sentence in SENTENCE_RE.findall(original):
            if sentence and detect_injection(sentence)["hit"]:
                removed += 1
                continue
            kept.append(sentence)
        text = "".join(kept).strip()
        if not text:
            text = "（该段资料包含可疑指令，已整体忽略）"
        item["text"] = text
        clean.append(item)
        if removed:
            records.append({"source": "[来源%d]" % i, "removed_sentences": removed})
    return clean, {"checked": len(clean), "removed": records,
                   "hit": bool(records)}


# ---------------- 输出清洗 ----------------
SCRIPT_RE = re.compile(r"<\s*(script|style)[^>]*>.*?<\s*/\s*\1\s*>", re.I | re.S)
TAG_RE = re.compile(r"<[^>]{1,200}>")
DANGEROUS_PROTOCOL_RE = re.compile(r"(javascript|vbscript|data)\s*:", re.I)


def _clean_text(text, changes):
    if not isinstance(text, str) or not text:
        return text
    cleaned = SCRIPT_RE.sub("", text)
    cleaned = TAG_RE.sub("", cleaned)
    cleaned = DANGEROUS_PROTOCOL_RE.sub("", cleaned)
    if cleaned != text:
        changes.append("html/protocol")
    return cleaned


def sanitize_output(result):
    """显示或保存前清洗模型输出中的 HTML 标签与危险协议。

    只处理字符串字段，不改结构；返回 (清洗后结果, 处理记录)。
    """
    changes = []
    if not isinstance(result, dict):
        return result, changes
    clean = dict(result)
    for key in ("summary", "verdict", "checks", "text"):
        if key in clean:
            clean[key] = _clean_text(clean[key], changes)
    for key in ("reasons", "risks", "actions", "citations"):
        if isinstance(clean.get(key), list):
            clean[key] = [_clean_text(str(x), changes) for x in clean[key]]
    return clean, sorted(set(changes))
