"""实验8 接口层：/api/advisor/tasks 系列。

契约（前端与报告 2.1 保持一致）：
POST   /api/advisor/tasks                 创建任务 → 202 {task_no,status,...}
GET    /api/advisor/tasks/<task_no>       查询状态/结果（刷新恢复用）
POST   /api/advisor/tasks/<task_no>/cancel 取消 → 200 / 409 已完成
POST   /api/advisor/tasks/<task_no>/retry  失败重试或重新生成 → 202 新任务
POST   /api/advisor/tasks/<task_no>/save   保存人工修改稿
POST   /api/advisor/tasks/<task_no>/handoff 转人工处理
"""
import logging

from django.shortcuts import get_object_or_404
from rest_framework import status as http
from rest_framework.decorators import api_view
from rest_framework.response import Response

from advisor.models import AdvisorTask
from advisor.serializers import (EditSerializer, HandoffSerializer,
                                 TaskCreateSerializer, task_payload)
from advisor.services import cancel_task, create_task, dispatch

logger = logging.getLogger("advisor")


def _error(code, message, http_status, fields=None):
    body = {"code": code, "message": message}
    if fields:
        body["fields"] = fields
    return Response(body, status=http_status)


def _task(task_no):
    return get_object_or_404(AdvisorTask, task_no=task_no)


@api_view(["POST"])
def create(request):
    s = TaskCreateSerializer(data=request.data)
    if not s.is_valid():
        return _error("VALIDATION_ERROR", "输入不合法，请按提示修改后重试",
                      http.HTTP_400_BAD_REQUEST,
                      {k: [str(x) for x in v] for k, v in s.errors.items()})
    task, dedup = create_task(s.validated_data)
    if not dedup:
        dispatch(task)
    logger.info("http create task=%s dedupe=%s", task.task_no, dedup)
    code = http.HTTP_200_OK if dedup else http.HTTP_202_ACCEPTED
    return Response(task_payload(task, deduplicated=dedup), status=code)


@api_view(["GET"])
def detail(request, task_no):
    return Response(task_payload(_task(task_no)))


@api_view(["POST"])
def cancel(request, task_no):
    task = _task(task_no)
    if task.status in (AdvisorTask.STATUS_SUCCESS, AdvisorTask.STATUS_FAILED):
        return _error("TASK_FINISHED", "任务已结束，无需取消；如需重新评估请使用重试",
                      http.HTTP_409_CONFLICT)
    if task.status == AdvisorTask.STATUS_CANCELLED:
        return Response(task_payload(task))
    task = cancel_task(task)
    return Response(task_payload(task))


@api_view(["POST"])
def retry(request, task_no):
    old = _task(task_no)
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
    task, _ = create_task(s.validated_data, parent_task_no=old.task_no)
    dispatch(task)
    logger.info("http retry old=%s new=%s", old.task_no, task.task_no)
    return Response(task_payload(task), status=http.HTTP_202_ACCEPTED)


@api_view(["POST"])
def save_edit(request, task_no):
    task = _task(task_no)
    if task.status != AdvisorTask.STATUS_SUCCESS:
        return _error("TASK_NOT_READY", "任务尚未成功完成，不能保存修改稿",
                      http.HTTP_409_CONFLICT)
    s = EditSerializer(data=request.data)
    if not s.is_valid():
        return _error("VALIDATION_ERROR", "修改稿格式不合法",
                      http.HTTP_400_BAD_REQUEST, s.errors)
    task.edited_json = s.validated_data
    from django.utils import timezone
    task.saved_at = timezone.now()
    task.save(update_fields=["edited_json", "saved_at", "updated_at"])
    logger.info("save task=%s", task.task_no)
    return Response(task_payload(task))


@api_view(["POST"])
def handoff(request, task_no):
    task = _task(task_no)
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
    task = _task(task_no)
    from django.utils import timezone
    task.abandoned = True
    task.abandoned_at = timezone.now()
    task.save(update_fields=["abandoned", "abandoned_at", "updated_at"])
    logger.info("abandon task=%s", task.task_no)
    return Response(task_payload(task))
