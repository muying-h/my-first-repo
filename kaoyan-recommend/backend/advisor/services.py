"""实验8 任务调度与状态机（对应任务书 2.3/2.4）。

状态：waiting（排队等待）→ processing（处理中）→ success / failed；任意阶段可 cancelled。
- 任务记录落库，刷新页面后按 task_no 恢复；
- 两个任务各自持有独立编号与输入快照，结果不共享；
- 取消：立即把任务置为 cancelled 并停止界面轮询；正在执行的 Ollama 调用无法中断，
  但会在重试前检查取消标记，且迟到结果一律丢弃，不写回任务；
- 故障注入：simulate=timeout/error 用于演示 AI 不可用时的降级流程（默认关闭）。
"""
import json
import logging
import os
import random
import threading
import time
import traceback
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, close_old_connections, transaction
from django.utils import timezone

from advisor import config as C
from advisor import security
from advisor import uncertainty
from advisor.advisor import advise_v10, rule_baseline
from advisor.models import AdvisorTask

logger = logging.getLogger("advisor")

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASK_LOG_DIR = os.path.join(BACKEND, "rag", "run_log")


class RateLimited(Exception):
    """请求频率超过上限；携带建议的重试等待秒数。"""

    def __init__(self, retry_after=60):
        super().__init__("rate limited")
        self.retry_after = retry_after


def check_rate_limit(visitor_id, client_ip):
    """按访客（无访客时按 IP）限制创建任务的频率，防止刷模型调用。

    固定窗口计数：窗口内第 N+1 次请求被拒绝，并返回剩余窗口时间。
    """
    limit = getattr(settings, "ADVISOR_RATE_LIMIT_PER_MIN", 40)
    key = "advisor:rate:%s" % (visitor_id or client_ip or "anonymous")
    if cache.add(key, 1, 60):
        return
    try:
        count = cache.incr(key)
    except ValueError:  # 恰好过期：重新开窗
        cache.set(key, 1, 60)
        return
    if count > limit:
        raise RateLimited(60)



def new_task_no():
    """人可读、可检索的任务编号：ADV-日期-时分秒-随机位。"""
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
    return "ADV-%s-%04X" % (stamp, random.randint(0, 0xFFFF))


def create_task(data, parent_task_no="", visitor_id=""):
    """创建任务；client_token 相同则直接返回已有任务（幂等，防重复提交）。

    实验10：入库前统一脱敏，数据库与接口只保留脱敏后的输入；
    原始文本仅在本次请求内存中使用。
    """
    token = (data.get("client_token") or "").strip() or None
    if token:
        existing = AdvisorTask.objects.filter(client_token=token).first()
        if existing:
            logger.info("dedupe task=%s token=%s", existing.task_no, token)
            return existing, True

    raw_profile = {
        "target_university": data["university"],
        "target_major": data["major"],
        "score": data["score"],
        "background": data.get("background", ""),
        "region": data.get("region", ""),
    }
    profile, pii_stats = security.redact_with_stats(raw_profile)
    security_json = {"redacted": pii_stats,
                     "injection": {"direct": {"hit": False, "rules": []}}}
    task = AdvisorTask(
        task_no=new_task_no(),
        client_token=token,
        visitor_id=visitor_id or "",
        parent_task_no=parent_task_no,
        university=profile["target_university"],
        major=profile["target_major"],
        score=profile["score"],
        background=profile["background"],
        region=profile["region"],
        input_json=profile,
        simulate=data.get("simulate", ""),
        security_json=security_json,
    )
    try:
        with transaction.atomic():
            task.save()
    except IntegrityError:
        # 并发双击时唯一键兜底：返回先创建的那条，保证只执行一次
        existing = AdvisorTask.objects.filter(client_token=token).first()
        if existing:
            return existing, True
        raise
    logger.info("create task=%s input=%s simulate=%s",
                task.task_no, json.dumps(profile, ensure_ascii=False),
                task.simulate or "-")
    return task, False


def dispatch(task):
    """后台线程执行，接口立即返回 202，由前端轮询状态。"""
    th = threading.Thread(target=run_task, args=(task.pk,),
                          name="advisor-%s" % task.task_no, daemon=True)
    th.start()


def _cancelled(pk):
    return AdvisorTask.objects.filter(pk=pk, status=AdvisorTask.STATUS_CANCELLED).exists()


def _rule_view(profile):
    """AI 不可用时，规则引擎给出的非 AI 结果（明确标注为降级结果）。"""
    try:
        r = rule_baseline(profile, save_log=False)
    except Exception:
        logger.exception("rule fallback failed")
        return None
    return {
        "status": r.get("status"),
        "verdict": r.get("verdict"),
        "gap": r.get("gap"),
        "summary": r.get("text", ""),
        "reasons": [],
        "risks": ["该结论由规则引擎生成，未经过模型解释与检索佐证"],
        "actions": ["核对官网复试线与报录比", "如仍无把握，转人工咨询"],
        "citations": [],
        "sources": [],
        "checks": "规则引擎（降级）",
        "degraded": True,
        "error": None,
        # 实验11：降级路径的不确定性归到表达层（模型不可用），证据层不评价
        "uncertainty": uncertainty.attribute(
            {"status": "fallback", "degraded": True}, None, [], r.get("gap")),
        "invalidations": [],
    }


def _finish_failed(task, code, message, result=None):
    now = timezone.now()
    if result:
        result, _ = security.sanitize_output(result)
        result, _ = security.redact_with_stats(result)
    updated = (AdvisorTask.objects.filter(pk=task.pk)
               .exclude(status=AdvisorTask.STATUS_CANCELLED)
               .update(status=AdvisorTask.STATUS_FAILED, error_code=code,
                       error_message=message, degraded=True, result_json=result,
                       finished_at=now, updated_at=now))
    task.refresh_from_db()
    if not updated:
        task.late_discarded = bool(result)
        task.save(update_fields=["late_discarded", "updated_at"])
        logger.info("task=%s cancelled before failure write, result discarded",
                    task.task_no)
        return
    logger.warning("task=%s failed code=%s msg=%s", task.task_no, code, message)
    _save_task_log(task)


def _save_task_log(task):
    try:
        os.makedirs(TASK_LOG_DIR, exist_ok=True)
        path = os.path.join(TASK_LOG_DIR, "task_%s.json" % task.task_no)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({
                "task_no": task.task_no,
                "status": task.status,
                "input": task.input_json,
                "simulate": task.simulate,
                "error": {"code": task.error_code, "message": task.error_message},
                "degraded": task.degraded,
                "cancel_requested": task.cancel_requested,
                "late_discarded": task.late_discarded,
                "attempts": task.attempts,
                "model": task.model_name,
                "elapsed_seconds": task.elapsed_seconds,
                "result": task.result_json,
                "security": task.security_json or {},
                "created_at": task.created_at.isoformat() if task.created_at else None,
                "finished_at": task.finished_at.isoformat() if task.finished_at else None,
            }, f, ensure_ascii=False, indent=1)
    except OSError:
        logger.warning("task log write failed task=%s", task.task_no)


def run_task(pk):
    """后台执行入口；所有异常都转为任务失败，不让线程静默退出。"""
    close_old_connections()
    try:
        task = AdvisorTask.objects.get(pk=pk)
        if task.status == AdvisorTask.STATUS_CANCELLED:
            return
        now = timezone.now()
        # 原子更新：避免“取消”与“开始处理”并发时把 cancelled 覆盖回 processing
        claimed = (AdvisorTask.objects.filter(pk=pk,
                                             status=AdvisorTask.STATUS_WAITING)
                   .update(status=AdvisorTask.STATUS_PROCESSING,
                           started_at=now, updated_at=now))
        task.refresh_from_db()
        if not claimed or task.status != AdvisorTask.STATUS_PROCESSING:
            logger.info("task=%s not claimed (status=%s)", task.task_no, task.status)
            return
        logger.info("start task=%s", task.task_no)

        profile = task.input_json

        # ---- 故障注入：演示 AI 不可用 ----
        if task.simulate == "timeout":
            time.sleep(2)
            task.refresh_from_db()
            if task.status == AdvisorTask.STATUS_CANCELLED:
                return
            _finish_failed(task, "AI_TIMEOUT",
                           "模型服务超时（模拟）：请求超过 90 秒未返回，已切换规则结论。",
                           _rule_view(profile))
            return
        if task.simulate == "error":
            time.sleep(1)
            task.refresh_from_db()
            if task.status == AdvisorTask.STATUS_CANCELLED:
                return
            _finish_failed(task, "AI_UNAVAILABLE",
                           "模型服务不可用（模拟）：Ollama 连接失败（HTTP 503），已切换规则结论。",
                           _rule_view(profile))
            return

        # ---- 正式链路：实验7 advise_v10，带任务级超时 ----
        holder = {}

        def work():
            try:
                holder["result"] = advise_v10(profile, verbose=False, save_log=True,
                                             should_stop=lambda: _cancelled(pk))
            except Exception as exc:  # noqa: BLE001 - 记录后统一降级
                holder["error"] = exc
                holder["traceback"] = traceback.format_exc()

        ai = threading.Thread(target=work, name="advisor-ai-%s" % task.task_no,
                              daemon=True)
        ai.start()
        ai.join(getattr(settings, "ADVISOR_TASK_TIMEOUT", 150))
        close_old_connections()

        task.refresh_from_db()
        if task.status == AdvisorTask.STATUS_CANCELLED:
            # 取消后迟到的结果：只记录，不覆盖任务结果
            task.late_discarded = bool(holder)
            task.save(update_fields=["late_discarded", "updated_at"])
            logger.info("task=%s cancelled, late=%s", task.task_no, task.late_discarded)
            _save_task_log(task)
            return

        if ai.is_alive():
            _finish_failed(task, "AI_TIMEOUT",
                           "模型服务超时：任务超过 %s 秒未完成，已切换规则结论。"
                           % getattr(settings, "ADVISOR_TASK_TIMEOUT", 150),
                           _rule_view(profile))
            return

        if "error" in holder:
            logger.error("task=%s ai exception\n%s", task.task_no, holder["traceback"])
            _finish_failed(task, "AI_ERROR",
                           "AI 模块执行异常，已切换规则结论（详见服务端日志）。",
                           _rule_view(profile))
            return

        result = holder.get("result") or {}
        # 实验8 缺陷修复：拒答/信息不足分支在原型里用 text 承载说明，
        # 界面统一读取 summary，这里在写入任务前补齐，避免提示框为空。
        if not result.get("summary") and result.get("text"):
            result["summary"] = result["text"]
        # 实验10：写库前清洗输出中的 HTML/危险协议，并对结果做 PII 兜底脱敏
        advisor_security = dict(result.get("security") or {})
        result, removed = security.sanitize_output(result)
        result, result_pii = security.redact_with_stats(result)
        sec = dict(task.security_json or {})
        sec.setdefault("injection", {})
        if advisor_security.get("indirect"):
            sec["injection"]["indirect"] = advisor_security["indirect"]
        sec["output"] = {"sanitized": removed, "redacted": result_pii}
        # 实验12：把已通过审核的经验投稿附在结果里（仅展示，未参与判定）
        try:
            from contrib import service as community
            result["community"] = community.related_posts(
                profile.get("target_university", ""),
                profile.get("target_major", ""))
        except Exception:  # 投稿表不存在或查询失败不影响主链路
            logger.warning("community posts unavailable", exc_info=True)
            result["community"] = []
        advisor_status = result.get("status", "failed")
        now = timezone.now()
        # 只在任务仍为 processing 时写入成功结果；已取消则视为迟到结果丢弃
        updated = (AdvisorTask.objects.filter(pk=task.pk,
                                             status=AdvisorTask.STATUS_PROCESSING)
                   .update(status=AdvisorTask.STATUS_SUCCESS,
                           result_json=result,
                           security_json=sec,
                           model_name=result.get("model", "") or C.GEN_MODEL,
                           attempts=len(result.get("attempts") or []),
                           elapsed_seconds=result.get("elapsed_seconds"),
                           degraded=advisor_status == C.STATUS_FALLBACK,
                           finished_at=now, updated_at=now))
        task.refresh_from_db()
        if not updated:
            task.late_discarded = True
            task.save(update_fields=["late_discarded", "updated_at"])
            logger.info("task=%s late result discarded", task.task_no)
            _save_task_log(task)
            return
        logger.info("done task=%s advisor_status=%s verdict=%s attempts=%s",
                    task.task_no, advisor_status, result.get("verdict"),
                    task.attempts)
        _save_task_log(task)
    except Exception:
        logger.exception("task worker crashed pk=%s", pk)
        try:
            task = AdvisorTask.objects.get(pk=pk)
            _finish_failed(task, "TASK_ERROR", "任务执行异常，请重试或转人工。")
        except Exception:
            logger.exception("cannot mark task failed pk=%s", pk)
    finally:
        close_old_connections()


def cancel_task(task):
    """取消：立即结束界面等待；模型调用不强行中断，但结果会被丢弃。"""
    now = timezone.now()
    updated = (AdvisorTask.objects
               .filter(pk=task.pk, status__in=[AdvisorTask.STATUS_WAITING,
                                               AdvisorTask.STATUS_PROCESSING])
               .update(cancel_requested=True,
                       status=AdvisorTask.STATUS_CANCELLED,
                       finished_at=now, updated_at=now))
    task.refresh_from_db()
    if updated:
        logger.info("cancel task=%s", task.task_no)
    else:
        logger.info("cancel skipped task=%s status=%s", task.task_no, task.status)
    return task


def cleanup(days=None):
    """清理过期任务（默认保留 7 天），返回删除条数。"""
    days = days if days is not None else getattr(settings, "ADVISOR_RETENTION_DAYS", 7)
    deadline = timezone.now() - timedelta(days=days)
    qs = AdvisorTask.objects.filter(status__in=[
        AdvisorTask.STATUS_SUCCESS, AdvisorTask.STATUS_FAILED,
        AdvisorTask.STATUS_CANCELLED], finished_at__lt=deadline)
    count = qs.count()
    qs.delete()
    logger.info("cleanup removed=%s older_than=%s days", count, days)
    return count
