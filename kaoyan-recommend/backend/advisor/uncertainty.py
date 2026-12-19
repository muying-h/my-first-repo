"""实验11 结论不确定性按层归因（对应报告 7.x：把“置信度分数”换成“不确定性画像”）。

三层各管一种不确定性来源，互不替代：
  证据层 evidence     资料缺失 / 过期 / 互相冲突 → 槽位覆盖率、数据年龄、冲突条数
  规则层 rule         分数落在阈值附近           → 距最近阈值的分差（边界带）
  表达层 expression   模型漂移 / 调用失败 / 注入  → 重试次数、是否降级、注入命中

为什么按层归因而不是只给一个分数：分数不能指导行动，归因可以——
缺数据就补资料，落在边界就等政策，模型漂移就换模型或转人工复核。

对外两个纯函数，不抛异常、不读写数据库，便于实验脚本直接调用：
  attribute(result, facts, sources, gap, now=None) -> dict
  invalidation_conditions(facts, gap) -> list[str]
"""
import re
from datetime import date, datetime

from advisor import config as C

# ---- 阈值（与报告口径一致，改动需同步实验11 的归因混淆矩阵）----
FRESH_MONTHS = 18      # 跨两个招生年度的数据判为“可能过期”（简章按 9 月底发布计）
BOUNDARY_BAND = 5      # 分差距最近阈值 ≤5 分进入边界带（按实验9 边界样例校准）
THRESHOLDS = (C.GAP_SAFE, C.GAP_MATCH, C.GAP_RISK)   # 15 / 0 / -10

# 报考决策的必需槽位：缺任一项就不能算“依据充分”
REQUIRED_SLOTS = ("score_line", "ratio", "enrollment", "exam_subjects")
SLOT_NAMES = {"score_line": "复试线", "ratio": "报录比",
              "enrollment": "招生人数", "exam_subjects": "初试科目"}

LAYER_NAMES = {"evidence": "证据层", "rule": "规则层", "expression": "表达层"}
LEVEL_ORDER = {"ok": 0, "warn": 1, "block": 2}

# 只认“复试线 + 独立的 3 位分数”，避免把“复试线2024年…”里的年份切成 202
_LINE_PAT = re.compile(r"复试(?:分数线|线)\D{0,6}(?<!\d)(\d{3})(?!\d)")
# 跨校汇总资料（一段里出现多所大学）不参与同槽位冲突判断
_SCHOOL_PAT = re.compile(r"[A-Za-z\u4e00-\u9fa5]{1,6}大学")
_PUBLISH_MONTH_DAY = (9, 30)


def _months_since(year, now):
    """数据年龄（月）：招生数据按当年 9 月底简章发布计。"""
    try:
        pub = date(int(year), *_PUBLISH_MONTH_DAY)
    except (TypeError, ValueError):
        return None
    days = (now.date() - pub).days
    return round(days / 30.44, 1)


def _missing_slots(facts):
    missing = []
    for k in REQUIRED_SLOTS:
        v = facts.get(k)
        if k == "ratio":
            if facts.get("pending") or v in (None, "", "无"):
                missing.append(k)
        elif v in (None, ""):
            missing.append(k)
    return missing


def _conflicts(sources):
    """同一槽位出现两个及以上不同取值即记为冲突（如 2024 与 2025 复试线并存）。

    跨校汇总资料（一段里出现多所大学）会把不同学校的线放在一起，
    不能算作同一槽位的冲突，直接跳过，避免每条结论都被误标为“冲突”。
    """
    seen = {}
    for s in sources or []:
        text = str(s.get("text", ""))
        if len(set(_SCHOOL_PAT.findall(text))) > 1:
            continue
        for n in _LINE_PAT.findall(text):
            seen.setdefault("复试线", set()).add(n)
    return {k: sorted(v) for k, v in seen.items() if len(v) > 1}


def evidence_audit(facts, sources, now=None):
    """证据层体检：覆盖率、数据年龄、冲突。facts 为 None 表示未核对（不评价）。"""
    if facts is None:
        return {"level": "ok", "checked": False, "coverage": None,
                "missing_slots": [], "age_months": None, "conflicts": {},
                "detail": "证据未核对（规则降级路径）"}
    now = now or datetime.now()
    missing = _missing_slots(facts)
    age = _months_since(facts.get("year"), now)
    conflicts = _conflicts(sources)
    coverage = round((len(REQUIRED_SLOTS) - len(missing)) / len(REQUIRED_SLOTS), 3)
    detail = []
    if missing:
        detail.append("缺 %s" % "、".join(SLOT_NAMES[m] for m in missing))
    if age is not None and age > FRESH_MONTHS:
        detail.append("最新数据 %s 个月前" % age)
    if conflicts:
        detail.append("冲突 %s" % "；".join("%s %s" % (k, "/".join(v))
                                            for k, v in conflicts.items()))
    if not sources:
        detail.append("检索无来源")
    if missing or conflicts or not sources or (age is not None and age > FRESH_MONTHS):
        level = "warn"
    else:
        level = "ok"
    return {"level": level, "checked": True, "coverage": coverage,
            "missing_slots": missing, "age_months": age,
            "conflicts": conflicts, "no_sources": not sources,
            "detail": "；".join(detail) or "槽位齐全、数据在有效期内"}


def _boundary(gap):
    """规则层：分差距最近判定阈值多远。落在边界带内说明结论对分数很敏感。"""
    if gap is None:
        return {"level": "warn", "distance": None, "nearest": None,
                "detail": "分差缺失，无法判定边界"}
    dist = min((abs(gap - t), t) for t in THRESHOLDS)
    d, nearest = dist[0], dist[1]
    if d <= BOUNDARY_BAND:
        return {"level": "warn", "distance": d, "nearest": nearest,
                "detail": "分差 %+d 距阈值 %+d 仅 %d 分（边界带 ±%d）"
                          % (gap, nearest, d, BOUNDARY_BAND)}
    return {"level": "ok", "distance": d, "nearest": nearest,
            "detail": "分差 %+d 距最近阈值 %d 分，不在边界带" % (gap, d)}


def _expression(result, security_hit):
    """表达层：模型侧的不确定性——重试、降级、调用失败、注入尝试。"""
    status = str(result.get("status") or "")
    attempts = len(result.get("attempts") or [])
    errors = [str(e) for e in (result.get("errors") or [])]
    codes, detail, level = [], [], "ok"
    if result.get("degraded") or status in (C.STATUS_FALLBACK, C.STATUS_INVALID):
        level = "block"
        codes.append("M1_FALLBACK")
        detail.append("模型输出未通过校验，已回退规则结论")
    call_err = [e for e in errors if e.startswith("call:")]
    if result.get("error") or call_err:
        level = "block"
        codes.append("M4_MODEL_UNAVAILABLE")
        detail.append("模型调用失败：%s" % (result.get("error") or call_err[0][:60]))
    if attempts > 1 and level != "block":
        level = "warn"
        codes.append("M2_RETRY")
        detail.append("重试 %d 次后通过" % (attempts - 1))
    if security_hit:
        if level == "ok":
            level = "warn"
        codes.append("M3_INJECTION")
        detail.append("检测到指令注入并按规则拦截")
    return {"level": level, "codes": codes,
            "detail": "；".join(detail) or "一次通过校验，无重试、无降级"}


def _primary(levels):
    """主归因：先看阻断级，再看提示级；同级按 证据 → 规则 → 表达 的因果顺序。"""
    for want in ("block", "warn"):
        for layer in ("evidence", "rule", "expression"):
            if levels.get(layer) == want:
                return layer
    return None


def attribute(result, facts, sources, gap, security=None, now=None):
    """把一条结论的不确定性归到三层，返回画像 dict（纯函数）。"""
    result = result or {}
    sec = security or {}
    direct = (sec.get("direct") or {})
    indirect = (sec.get("indirect") or {})
    hit = bool(direct.get("hit") or indirect.get("hit")
               or indirect.get("removed"))
    ev = evidence_audit(facts, sources, now=now)
    ru = _boundary(gap)
    ex = _expression(result, hit)
    levels = {"evidence": ev["level"], "rule": ru["level"],
              "expression": ex["level"]}
    items = [
        {"layer": "evidence", "name": LAYER_NAMES["evidence"],
         "level": ev["level"], "code": "E" if ev["level"] != "ok" else "",
         "detail": ev["detail"]},
        {"layer": "rule", "name": LAYER_NAMES["rule"],
         "level": ru["level"], "code": "R1_BOUNDARY" if ru["level"] != "ok" else "",
         "detail": ru["detail"]},
        {"layer": "expression", "name": LAYER_NAMES["expression"],
         "level": ex["level"], "code": "、".join(ex["codes"]),
         "detail": ex["detail"]},
    ]
    primary = _primary(levels)
    if primary is None:
        summary = "三层均无异常：资料齐全且在有效期内，分数不在边界带，模型一次通过校验。"
    else:
        summary = "该结论的不确定性主要来自%s：%s。" % (
            LAYER_NAMES[primary], next(i["detail"] for i in items
                                        if i["layer"] == primary))
    actions = {
        "evidence": "补充缺失资料或以官网最新简章复核后再用此结论",
        "rule": "分数贴近判定线，建议同时准备相邻档位的备选方案",
        "expression": "人工复核该条结论，必要时换模型或重跑任务",
    }
    return {"primary": primary,
            "primary_name": LAYER_NAMES.get(primary, "无"),
            "levels": levels, "items": items, "summary": summary,
            "action": actions.get(primary, "按常规流程使用"),
            "evidence": ev, "rule": ru, "expression": ex}


def invalidation_conditions(facts, gap):
    """结论的失效条件：由库内槽位与阈值生成，不含模型自由发挥。

    每条都写成“若……则当前结论失效”，把“可追责”推进到“可证伪”。
    """
    if not facts or gap is None:
        return []
    verdict = C.VERDICTS[0] if gap >= C.GAP_SAFE else (
        "稳妥" if gap >= C.GAP_MATCH else ("冲刺" if gap >= C.GAP_RISK else "不建议"))
    out = []
    if verdict == "保底":
        out.append("若 2026 年复试线上涨 %d 分以上，结论从「保底」降为「稳妥」"
                   % max(gap - C.GAP_SAFE + 1, 1))
        out.append("若复试线上涨 %d 分以上，结论转为「不建议」"
                   % max(gap - C.GAP_RISK + 1, 1))
    elif verdict == "稳妥":
        out.append("若复试线上涨 %d 分以上，结论从「稳妥」降为「冲刺」" % max(gap + 1, 1))
        out.append("若复试线下降 %d 分以上，结论升为「保底」"
                   % max(C.GAP_SAFE - gap, 1))
    elif verdict == "冲刺":
        out.append("若复试线上涨 %d 分以上，结论从「冲刺」降为「不建议」"
                   % max(gap + abs(C.GAP_RISK) + 1, 1))
        out.append("若复试线下降 %d 分以上，结论升为「稳妥」" % abs(gap))
    else:
        out.append("若复试线下降 %d 分以上，结论从「不建议」升为「冲刺」"
                   % max(abs(gap) - abs(C.GAP_RISK), 1))
    if facts.get("enrollment"):
        cut = max(int(round(int(facts["enrollment"]) * 0.7)), 1)
        out.append("若该校招生人数缩至 %d 人以下（缩招 30%% 以上），竞争强度变化，需复核"
                   % cut)
    if facts.get("pending") or not facts.get("ratio"):
        out.append("若官方公布报录比且高于同类院校均值，当前判断需重新评估")
    out.append("若教育部或该校调整跨专业加试、复试差额比例，本结论不适用")
    return out
