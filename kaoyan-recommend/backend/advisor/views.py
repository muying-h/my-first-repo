"""实验8 接口层：/api/advisor/tasks 系列。

契约（前端与报告 2.1 保持一致）：
POST   /api/advisor/tasks                 创建任务 → 202 {task_no,status,...}
GET    /api/advisor/tasks                 我的评估记录列表（需 X-Visitor-Id）
DELETE /api/advisor/tasks                 清空当前访客的全部记录
GET    /api/advisor/tasks/<task_no>       查询状态/结果（刷新恢复用）
DELETE /api/advisor/tasks/<task_no>       删除单条记录
POST   /api/advisor/tasks/<task_no>/cancel 取消 → 200 / 409 已完成
POST   /api/advisor/tasks/<task_no>/retry  失败重试或重新生成 → 202 新任务
POST   /api/advisor/tasks/<task_no>/save   保存人工修改稿
POST   /api/advisor/tasks/<task_no>/handoff 转人工处理
POST   /api/advisor/tasks/<task_no>/abandon 放弃结果
"""
import logging
import re

from django.conf import settings
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import status as http
from rest_framework.decorators import api_view
from rest_framework.response import Response

from advisor.models import AdvisorTask
from advisor.security import detect_injection
from advisor.serializers import (EditSerializer, HandoffSerializer,
                                 TaskCreateSerializer, task_payload,
                                 task_summary)
from advisor.services import (RateLimited, cancel_task, check_rate_limit,
                              create_task, dispatch)

logger = logging.getLogger("advisor")

# 匿名访客标识由前端生成（UUID 或等长随机串），只允许安全字符
VISITOR_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def _error(code, message, http_status, fields=None):
    body = {"code": code, "message": message}
    if fields:
        body["fields"] = fields
    return Response(body, status=http_status)


def _visitor(request):
    raw = (request.headers.get("X-Visitor-Id")
           or request.query_params.get("visitor_id") or "").strip()
    return raw if VISITOR_RE.match(raw) else ""


def _client_ip(request):
    # 只信任 TCP 对端地址，不读取可伪造的 X-Forwarded-For
    return (request.META.get("REMOTE_ADDR") or "").strip()


def _rate_guard(request):
    """创建任务前限流；超限返回 429 与 Retry-After，不进入模型调用。"""
    try:
        check_rate_limit(_visitor(request), _client_ip(request))
    except RateLimited as exc:
        resp = _error("RATE_LIMITED",
                      "请求过于频繁：同一访客每分钟最多创建 %d 个评估任务，请稍后重试"
                      % getattr(settings, "ADVISOR_RATE_LIMIT_PER_MIN", 40),
                      http.HTTP_429_TOO_MANY_REQUESTS)
        resp["Retry-After"] = str(exc.retry_after)
        logger.warning("rate limited visitor=%s ip=%s", _visitor(request)[:8],
                       _client_ip(request))
        return resp
    return None


def _task(task_no):
    return get_object_or_404(AdvisorTask, task_no=task_no)


def _owned(request, task_no):
    """读取任务并校验归属；旧数据没有访客标识时保持按任务编号可读。"""
    task = _task(task_no)
    visitor = _visitor(request)
    if task.visitor_id and task.visitor_id != visitor:
        raise Http404
    return task


@api_view(["GET", "POST", "DELETE"])
def collection(request):
    if request.method == "POST":
        return _create(request)
    if request.method == "DELETE":
        return _clear(request)
    return _list(request)


def _create(request):
    limited = _rate_guard(request)
    if limited:
        return limited
    s = TaskCreateSerializer(data=request.data)
    if not s.is_valid():
        return _error("VALIDATION_ERROR", "输入不合法，请按提示修改后重试",
                      http.HTTP_400_BAD_REQUEST,
                      {k: [str(x) for x in v] for k, v in s.errors.items()})
    text = " ".join(str(s.validated_data.get(k) or "")
                    for k in ("university", "major", "background", "region"))
    hit = detect_injection(text)
    if hit["hit"]:
        logger.warning("prompt injection blocked visitor=%s rules=%s",
                       _visitor(request)[:8], hit["rules"])
        return _error("PROMPT_INJECTION",
                      "输入包含试图改变模型任务指令的内容，已拒绝处理；"
                      "请只填写院校、专业与个人情况",
                      http.HTTP_400_BAD_REQUEST, {"text": hit["rules"]})
    task, dedup = create_task(s.validated_data, visitor_id=_visitor(request))
    if not dedup:
        dispatch(task)
    logger.info("http create task=%s dedupe=%s", task.task_no, dedup)
    code = http.HTTP_200_OK if dedup else http.HTTP_202_ACCEPTED
    return Response(task_payload(task, deduplicated=dedup), status=code)


def _list(request):
    visitor = _visitor(request)
    if not visitor:
        return _error("VISITOR_REQUIRED",
                      "缺少访客标识，无法读取本机评估记录；请刷新页面后重试",
                      http.HTTP_400_BAD_REQUEST)
    try:
        limit = int(request.query_params.get("limit", 50))
    except (TypeError, ValueError):
        limit = 50
    limit = min(max(limit, 1), 200)
    qs = AdvisorTask.objects.filter(visitor_id=visitor)
    return Response({
        "items": [task_summary(t) for t in qs[:limit]],
        "total": qs.count(),
    })


def _clear(request):
    visitor = _visitor(request)
    if not visitor:
        return _error("VISITOR_REQUIRED", "缺少访客标识，无法清空记录",
                      http.HTTP_400_BAD_REQUEST)
    qs = AdvisorTask.objects.filter(visitor_id=visitor)
    deleted = qs.count()
    qs.delete()
    logger.info("clear visitor=%s deleted=%s", visitor[:8], deleted)
    return Response({"deleted": deleted})


@api_view(["GET", "DELETE"])
def detail(request, task_no):
    task = _owned(request, task_no)
    if request.method == "DELETE":
        if not task.visitor_id or task.visitor_id != _visitor(request):
            raise Http404
        task.delete()
        logger.info("delete task=%s", task_no)
        return Response(status=http.HTTP_204_NO_CONTENT)
    return Response(task_payload(task))


@api_view(["POST"])
def cancel(request, task_no):
    task = _owned(request, task_no)
    if task.status in (AdvisorTask.STATUS_SUCCESS, AdvisorTask.STATUS_FAILED):
        return _error("TASK_FINISHED", "任务已结束，无需取消；如需重新评估请使用重试",
                      http.HTTP_409_CONFLICT)
    if task.status == AdvisorTask.STATUS_CANCELLED:
        return Response(task_payload(task))
    task = cancel_task(task)
    return Response(task_payload(task))


@api_view(["POST"])
def retry(request, task_no):
    limited = _rate_guard(request)
    if limited:
        return limited
    old = _owned(request, task_no)
    if old.status in (AdvisorTask.STATUS_WAITING, AdvisorTask.STATUS_PROCESSING):
        return _error("TASK_RUNNING", "任务仍在处理中，请等待结束或先取消后再重试",
                      http.HTTP_409_CONFLICT)
    data = dict(old.input_json)
    data.update({"university": old.university, "major": old.major,
                 "score": old.score, "background": old.background,
                 "region": old.region, "client_token": "", "simulate": ""})
    s = TaskCreateSerializer(data=data)
    if not s.is_valid():
        return _error("VALIDATION_ERROR", "原任务输入已失效，请重新填写",
                      http.HTTP_400_BAD_REQUEST, s.errors)
    task, _ = create_task(s.validated_data, parent_task_no=old.task_no,
                          visitor_id=old.visitor_id or _visitor(request))
    dispatch(task)
    logger.info("http retry old=%s new=%s", old.task_no, task.task_no)
    return Response(task_payload(task), status=http.HTTP_202_ACCEPTED)


@api_view(["POST"])
def save_edit(request, task_no):
    task = _owned(request, task_no)
    if task.status != AdvisorTask.STATUS_SUCCESS:
        return _error("TASK_NOT_READY", "任务尚未成功完成，不能保存修改稿",
                      http.HTTP_409_CONFLICT)
    s = EditSerializer(data=request.data)
    if not s.is_valid():
        return _error("VALIDATION_ERROR", "修改稿格式不合法",
                      http.HTTP_400_BAD_REQUEST, s.errors)
    if not s.validated_data.get("confirmed"):
        return _error("EDIT_NOT_CONFIRMED",
                      "保存修改稿会覆盖当前人工稿，需要用户在界面确认后提交",
                      http.HTTP_400_BAD_REQUEST,
                      {"confirmed": ["未确认保存"]})
    payload = dict(s.validated_data)
    payload.pop("confirmed", None)
    task.edited_json = payload
    from django.utils import timezone
    task.saved_at = timezone.now()
    task.save(update_fields=["edited_json", "saved_at", "updated_at"])
    logger.info("save task=%s", task.task_no)
    return Response(task_payload(task))


@api_view(["POST"])
def handoff(request, task_no):
    task = _owned(request, task_no)
    s = HandoffSerializer(data=request.data)
    if not s.is_valid():
        return _error("VALIDATION_ERROR", "转人工备注不合法",
                      http.HTTP_400_BAD_REQUEST, s.errors)
    from django.utils import timezone
    task.handoff = True
    task.handoff_note = s.validated_data["note"]
    task.handoff_at = timezone.now()
    task.save(update_fields=["handoff", "handoff_note", "handoff_at", "updated_at"])
    logger.info("handoff task=%s", task.task_no)
    return Response(task_payload(task))


@api_view(["POST"])
def abandon(request, task_no):
    """用户明确放弃本次结果；任务记录保留用于审计，不删除。"""
    task = _owned(request, task_no)
    from django.utils import timezone
    task.abandoned = True
    task.abandoned_at = timezone.now()
    task.save(update_fields=["abandoned", "abandoned_at", "updated_at"])
    logger.info("abandon task=%s", task.task_no)
    return Response(task_payload(task))
