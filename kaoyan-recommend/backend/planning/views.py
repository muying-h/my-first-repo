"""择校情报接口：只做信息整理与规则自查，不承诺录取，不进入 AI 判定链路。"""
from datetime import date

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import ChangeEvent, ProgramFact, ScoreOutcome

EDUCATIONS = ("本科应届", "本科往届", "同等学力", "专科")


def _program(university, major, year=None):
    qs = ProgramFact.objects.filter(university=university, major=major)
    if year:
        qs = qs.filter(year=year)
    return qs.order_by("-year").first()


def _program_row(p):
    return {
        "university": p.university, "major": p.major, "year": p.year,
        "source_level": p.source_level, "source_note": p.source_note,
        "fetched_at": p.fetched_at.strftime("%Y-%m-%d") if p.fetched_at else "",
    }


@api_view(["GET"])
def programs(request):
    qs = ProgramFact.objects.all()
    if request.query_params.get("university"):
        qs = qs.filter(university=request.query_params["university"])
    rows = [_program_row(p) for p in qs[:50]]
    return Response({"count": len(rows), "results": rows})


@api_view(["POST"])
def eligibility(request):
    data = request.data if isinstance(request.data, dict) else {}
    university = str(data.get("university") or "").strip()
    major = str(data.get("major") or "").strip()
    education = str(data.get("education") or "").strip()
    if not university or not major:
        return Response({"code": "VALIDATION_ERROR", "message": "请选择院校与专业"},
                        status=status.HTTP_400_BAD_REQUEST)
    if education not in EDUCATIONS:
        return Response({"code": "VALIDATION_ERROR",
                         "message": "学历类型只能是：%s" % " / ".join(EDUCATIONS)},
                        status=status.HTTP_400_BAD_REQUEST)
    try:
        graduation_year = int(data.get("graduation_year") or date.today().year)
    except (TypeError, ValueError):
        return Response({"code": "VALIDATION_ERROR", "message": "毕业年份需为整数"},
                        status=status.HTTP_400_BAD_REQUEST)
    if not (1980 <= graduation_year <= 2100):
        return Response({"code": "VALIDATION_ERROR", "message": "毕业年份超出合理范围"},
                        status=status.HTTP_400_BAD_REQUEST)
    cet4 = bool(data.get("cet4"))
    cet6 = bool(data.get("cet6"))
    cross_major = bool(data.get("cross_major"))

    p = _program(university, major, data.get("year"))
    if not p:
        return Response({"code": "NOT_FOUND", "message": "暂无该院校专业的情报数据"},
                        status=status.HTTP_404_NOT_FOUND)

    target_year = date.today().year
    checks = []

    def add(key, label, level, detail):
        checks.append({"key": key, "label": label, "status": level, "detail": detail})

    # 1) 学历类型与同等学力加试
    if education in ("同等学力", "专科"):
        if p.accepts_equal_education:
            add("education", "学历类型", "warn",
                "接受同等学力/专科报考；%s" % (p.equal_education_extra or "需按院校要求加试"))
        else:
            add("education", "学历类型", "fail", "该专业不接受同等学力/专科报考")
    else:
        add("education", "学历类型", "pass", "%s 可正常报考" % education)

    # 2) 毕业年限（只对同等学力/专科）
    if education in ("同等学力", "专科") and p.graduation_years_required > 0:
        have = target_year - graduation_year
        if have < p.graduation_years_required:
            add("graduation", "毕业年限", "fail",
                "要求毕业满 %d 年，按 %d 年入学计算当前为 %d 年"
                % (p.graduation_years_required, target_year, have))
        else:
            add("graduation", "毕业年限", "pass",
                "毕业 %d 年，满足要求（≥ %d 年）"
                % (have, p.graduation_years_required))
    else:
        add("graduation", "毕业年限", "pass", "无额外毕业年限要求")

    # 3) 四六级门槛
    if p.cet6_required:
        if cet6:
            add("cet", "英语门槛", "pass", "要求六级，已满足")
        else:
            add("cet", "英语门槛", "fail", "该专业要求六级成绩，当前未提供")
    elif p.cet4_required:
        if cet4 or cet6:
            add("cet", "英语门槛", "pass", "要求四级，已满足")
        else:
            add("cet", "英语门槛", "fail", "该专业要求四级成绩，当前未提供")
    else:
        add("cet", "英语门槛", "pass", "未设置四六级门槛")

    # 4) 跨考限制
    if not cross_major:
        add("cross", "跨考限制", "pass", "非跨考，不涉及跨考限制")
    elif p.accepts_cross_major:
        if p.cross_major_note:
            add("cross", "跨考限制", "warn", "接受跨考；%s" % p.cross_major_note)
        else:
            add("cross", "跨考限制", "pass", "接受跨考")
    else:
        add("cross", "跨考限制", "fail",
            "该专业不接受跨考%s" % ("；%s" % p.cross_major_note if p.cross_major_note else ""))

    fails = sum(1 for c in checks if c["status"] == "fail")
    warns = sum(1 for c in checks if c["status"] == "warn")
    return Response({
        "program": _program_row(p),
        "checks": checks,
        "summary": {"pass": len(checks) - fails - warns, "warn": warns, "fail": fails,
                    "eligible": fails == 0},
        "disclaimer": "自查结果只依据本地演示规则，不构成报考依据，请以院校当年招生简章为准。",
    })


@api_view(["GET"])
def quota(request):
    university = (request.query_params.get("university") or "").strip()
    major = (request.query_params.get("major") or "").strip()
    if not university or not major:
        return Response({"code": "VALIDATION_ERROR", "message": "请提供院校与专业"},
                        status=status.HTTP_400_BAD_REQUEST)
    p = _program(university, major, request.query_params.get("year"))
    if not p:
        return Response({"code": "NOT_FOUND", "message": "暂无该院校专业的情报数据"},
                        status=status.HTTP_404_NOT_FOUND)
    actual = max(p.enrollment_total - p.recommended_exempt - p.special_plan, 0)
    return Response({
        "university": p.university, "major": p.major, "year": p.year,
        "enrollment_total": p.enrollment_total,
        "recommended_exempt": p.recommended_exempt,
        "special_plan": p.special_plan,
        "actual_quota": actual,
        "formula": "真实统考名额 = 总计划 − 推免 − 专项计划",
        "source_level": p.source_level, "source_note": p.source_note,
        "fetched_at": p.fetched_at.strftime("%Y-%m-%d") if p.fetched_at else "",
    })


@api_view(["GET"])
def cost(request):
    university = (request.query_params.get("university") or "").strip()
    major = (request.query_params.get("major") or "").strip()
    if not university or not major:
        return Response({"code": "VALIDATION_ERROR", "message": "请提供院校与专业"},
                        status=status.HTTP_400_BAD_REQUEST)
    p = _program(university, major, request.query_params.get("year"))
    if not p:
        return Response({"code": "NOT_FOUND", "message": "暂无该院校专业的情报数据"},
                        status=status.HTTP_404_NOT_FOUND)
    dorm_per_year = p.dorm_per_year if p.dorm_available else 0
    per_year = p.tuition_per_year - p.scholarship_per_year + dorm_per_year
    return Response({
        "university": p.university, "major": p.major, "year": p.year,
        "years": p.years,
        "tuition_per_year": p.tuition_per_year,
        "scholarship_per_year": p.scholarship_per_year,
        "dorm_available": p.dorm_available,
        "dorm_per_year": dorm_per_year,
        "tuition_total": p.tuition_per_year * p.years,
        "scholarship_total": p.scholarship_per_year * p.years,
        "dorm_total": dorm_per_year * p.years,
        "net_cost": per_year * p.years,
        "formula": "三年净成本 =（学费 − 奖助 + 住宿费）× 学制",
        "note": "" if p.dorm_available else "该校不提供宿舍，校外租房成本未计入，请自行评估。",
        "source_level": p.source_level, "source_note": p.source_note,
        "fetched_at": p.fetched_at.strftime("%Y-%m-%d") if p.fetched_at else "",
    })


@api_view(["GET"])
def outcomes(request):
    university = (request.query_params.get("university") or "").strip()
    major = (request.query_params.get("major") or "").strip()
    if not university or not major:
        return Response({"code": "VALIDATION_ERROR", "message": "请提供院校与专业"},
                        status=status.HTTP_400_BAD_REQUEST)
    p = _program(university, major, request.query_params.get("year"))
    if not p:
        return Response({"code": "NOT_FOUND", "message": "暂无该院校专业的情报数据"},
                        status=status.HTTP_404_NOT_FOUND)
    try:
        score = int(request.query_params.get("score"))
    except (TypeError, ValueError):
        return Response({"code": "VALIDATION_ERROR", "message": "请提供有效的初试分数"},
                        status=status.HTTP_400_BAD_REQUEST)
    try:
        band = int(request.query_params.get("band") or 5)
    except (TypeError, ValueError):
        band = 5
    if not (0 <= score <= 500) or not (0 <= band <= 50):
        return Response({"code": "VALIDATION_ERROR", "message": "分数或分数段超出范围"},
                        status=status.HTTP_400_BAD_REQUEST)
    low, high = max(score - band, 0), min(score + band, 500)
    rows = list(ScoreOutcome.objects.filter(
        university=university, major=major, score__gte=low, score__lte=high))
    total = len(rows)
    dist = []
    for key, label in ScoreOutcome.OUTCOME_CHOICES:
        cnt = sum(1 for r in rows if r.outcome == key)
        dist.append({"outcome": key, "label": label, "count": cnt,
                     "pct": round(cnt * 100.0 / total, 1) if total else 0.0})
    samples = [{"year": r.year, "score": r.score, "outcome": r.outcome,
                "source_level": r.source_level} for r in rows[:12]]
    return Response({
        "university": university, "major": major, "year": p.year,
        "score": score, "band": band, "range": [low, high],
        "total": total, "distribution": dist, "samples": samples,
        "message": "" if total else "该分数段暂无样本；当前为本地演示数据，不代表真实统计。",
        "source_level": "演示数据",
    })


@api_view(["GET"])
def changes(request):
    qs = ChangeEvent.objects.all()
    if request.query_params.get("university"):
        qs = qs.filter(university=request.query_params["university"])
    if request.query_params.get("major"):
        qs = qs.filter(major__in=["", request.query_params["major"]])
    rows = [{
        "id": c.id, "university": c.university, "major": c.major,
        "effective_year": c.effective_year, "kind": c.kind,
        "kind_label": c.get_kind_display(), "title": c.title,
        "plain_text": c.plain_text, "source_level": c.source_level,
        "published_at": c.published_at.strftime("%Y-%m-%d") if c.published_at else "",
        "fetched_at": c.fetched_at.strftime("%Y-%m-%d") if c.fetched_at else "",
    } for c in qs[:50]]
    return Response({"count": len(rows), "results": rows})
