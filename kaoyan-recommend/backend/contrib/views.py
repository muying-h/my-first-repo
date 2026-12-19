"""投稿接口：POST 投稿（待审核）、GET 已通过列表。

与评估任务共用同一套防护：注入检测、PII 脱敏、按访客限流。
"""
import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from advisor import security
from advisor.services import RateLimited, check_rate_limit

from . import service
from .models import Post

logger = logging.getLogger("advisor")

MAX_TITLE = 80
MAX_BODY = 2000
MAX_NICK = 30


class PostCollection(APIView):
    def get(self, request):
        qs = Post.objects.filter(status=Post.STATUS_APPROVED)
        uni = (request.query_params.get("university") or "").strip()
        major = (request.query_params.get("major") or "").strip()
        if uni:
            qs = qs.filter(university=uni)
        if major:
            qs = qs.filter(major=major)
        try:
            limit = min(int(request.query_params.get("limit") or 10), 30)
        except ValueError:
            limit = 10
        rows = [{
            "id": p.id, "university": p.university, "major": p.major,
            "title": p.title, "body": p.body,
            "nickname": p.nickname or "匿名同学",
            "source_level": p.source_level,
            "created_at": p.created_at.strftime("%Y-%m-%d"),
        } for p in qs[:limit]]
        return Response({"count": len(rows), "results": rows})

    def post(self, request):
        visitor = request.headers.get("X-Visitor-Id", "")
        ip = (request.META.get("REMOTE_ADDR") or "")
        try:
            check_rate_limit(visitor, ip)
        except RateLimited as exc:
            resp = Response({"code": "RATE_LIMITED", "message": "投稿过于频繁，请稍后再试"},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
            resp["Retry-After"] = str(exc.retry_after)
            return resp

        data = request.data if isinstance(request.data, dict) else {}
        title = str(data.get("title") or "").strip()
        body = str(data.get("body") or "").strip()
        nick = str(data.get("nickname") or "").strip()
        university = str(data.get("university") or "").strip()
        major = str(data.get("major") or "").strip()

        fields = {}
        if not title or len(title) > MAX_TITLE:
            fields["title"] = "标题需为 1–%d 字" % MAX_TITLE
        if not body or len(body) > MAX_BODY:
            fields["body"] = "正文需为 1–%d 字" % MAX_BODY
        if len(nick) > MAX_NICK:
            fields["nickname"] = "昵称最多 %d 字" % MAX_NICK
        if fields:
            return Response({"code": "VALIDATION_ERROR", "fields": fields,
                             "message": "投稿内容不符合要求"},
                            status=status.HTTP_400_BAD_REQUEST)

        hit = security.detect_injection(title + " " + body)
        if hit.get("hit"):
            return Response({"code": "PROMPT_INJECTION",
                             "message": "正文包含可疑指令内容，已拒绝"},
                            status=status.HTTP_400_BAD_REQUEST)

        # 入库前脱敏：联系方式不落库，正文手机号/邮箱变占位符
        body, stats = security.redact_with_stats(body)
        post = Post.objects.create(
            university=university[:100], major=major[:100],
            title=title, body=body, nickname=nick,
            status=Post.STATUS_PENDING,
        )
        logger.info("contrib post=%s redacted=%s", post.id, stats)
        return Response({"id": post.id, "status": post.status,
                         "message": "已提交，审核通过后会出现在相关院校的结果页",
                         "redacted": stats},
                        status=status.HTTP_201_CREATED)
