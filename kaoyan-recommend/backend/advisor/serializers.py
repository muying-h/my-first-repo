"""实验8 接口契约：输入校验与任务输出格式。

界面只负责即时提示，真正的校验以本文件的 Serializer 为准：
- 必填：院校、专业、初试预估分；
- 分数范围 100~500 的整数，越界或非数字一律 400；
- 字符串长度限制，避免超长输入进入模型上下文；
- client_token 用于重复提交幂等，长度与字符集受限。
"""
from django.utils import timezone
from rest_framework import serializers

from .models import AdvisorTask


class TaskCreateSerializer(serializers.Serializer):
    university = serializers.CharField(max_length=100, trim_whitespace=True)
    major = serializers.CharField(max_length=100, trim_whitespace=True)
    score = serializers.IntegerField(min_value=100, max_value=500)
    background = serializers.CharField(max_length=200, required=False,
                                       allow_blank=True, default="")
    region = serializers.CharField(max_length=50, required=False,
                                   allow_blank=True, default="")
    client_token = serializers.CharField(max_length=64, required=False,
                                         allow_blank=True, default="")
    simulate = serializers.ChoiceField(choices=["", "timeout", "error"],
                                       required=False, default="")

    def validate_university(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("目标院校不能为空")
        return value

    def validate_major(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("目标专业不能为空")
        return value

    def validate_simulate(self, value):
        from django.conf import settings
        if value and not getattr(settings, "ADVISOR_ALLOW_FAULT_INJECTION", False):
            raise serializers.ValidationError("当前环境未开启故障注入")
        return value


class EditSerializer(serializers.Serializer):
    summary = serializers.CharField(max_length=1000, allow_blank=True)
    reasons = serializers.ListField(child=serializers.CharField(max_length=300),
                                    max_length=8, required=False, default=list)
    risks = serializers.ListField(child=serializers.CharField(max_length=300),
                                  max_length=8, required=False, default=list)
    actions = serializers.ListField(child=serializers.CharField(max_length=300),
                                    max_length=8, required=False, default=list)
    # 实验10：保存修改稿会覆盖人工稿，必须由界面确认后显式置 true
    confirmed = serializers.BooleanField(required=False, default=False)


class HandoffSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=500, allow_blank=True, default="")


def _iso(dt):
    if not dt:
        return None
    return timezone.localtime(dt).isoformat(timespec="seconds")


def _elapsed(task):
    if task.status == AdvisorTask.STATUS_PROCESSING and task.started_at:
        return round((timezone.now() - task.started_at).total_seconds(), 1)
    if task.elapsed_seconds is not None:
        return task.elapsed_seconds
    if task.started_at and task.finished_at:
        return round((task.finished_at - task.started_at).total_seconds(), 1)
    return 0


def task_payload(task, deduplicated=False):
    """统一的对外输出结构；前端只依赖这里，不直接读数据库字段。"""
    result = task.result_json or None
    return {
        "task_no": task.task_no,
        "status": task.status,
        "status_text": task.get_status_display(),
        "deduplicated": deduplicated,
        "created_at": _iso(task.created_at),
        "started_at": _iso(task.started_at),
        "finished_at": _iso(task.finished_at),
        "elapsed_seconds": _elapsed(task),
        "input": task.input_json,
        "result": result,
        "edited": task.edited_json or None,
        "saved_at": _iso(task.saved_at),
        "degraded": task.degraded,
        "error": ({"code": task.error_code, "message": task.error_message}
                  if task.error_code else None),
        "cancel_requested": task.cancel_requested,
        "late_discarded": task.late_discarded,
        "handoff": task.handoff,
        "handoff_note": task.handoff_note,
        "handoff_at": _iso(task.handoff_at),
        "abandoned": task.abandoned,
        "abandoned_at": _iso(task.abandoned_at),
        "model": task.model_name,
        "attempts": task.attempts,
        "simulate": task.simulate,
        "security": task.security_json or {},
        "parent_task_no": task.parent_task_no,
        "can_cancel": task.status in (AdvisorTask.STATUS_WAITING,
                                      AdvisorTask.STATUS_PROCESSING),
        "can_retry": task.status in (AdvisorTask.STATUS_FAILED,
                                     AdvisorTask.STATUS_SUCCESS),
        "poll_after_ms": 1500,
    }


def task_summary(task):
    """历史列表用的精简结构，不返回完整结果与来源，减少列表响应体积。"""
    result = task.result_json or {}
    edited = task.edited_json or {}
    summary = edited.get("summary") or result.get("summary") or ""
    return {
        "task_no": task.task_no,
        "status": task.status,
        "status_text": task.get_status_display(),
        "created_at": _iso(task.created_at),
        "finished_at": _iso(task.finished_at),
        "university": task.university,
        "major": task.major,
        "score": task.score,
        "verdict": result.get("verdict"),
        "summary": summary[:160],
        "degraded": task.degraded,
        "handoff": task.handoff,
        "abandoned": task.abandoned,
        "edited": bool(task.edited_json),
        "can_retry": task.status in (AdvisorTask.STATUS_FAILED,
                                     AdvisorTask.STATUS_SUCCESS),
    }
