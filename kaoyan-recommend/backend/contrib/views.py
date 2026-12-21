"""投稿与论坛接口：投稿（待审核）、已通过列表、投币、获币榜。

与评估任务共用同一套防护：注入检测、PII 脱敏、按访客限流。
论坛内容**不进入检索、不参与判定**，只作为“经验展示”，边界由实验13 的三道检查保证。
"""
import logging

from django.db import IntegrityError
from django.db.models import Count, F, Q, Sum
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from advisor import security
from advisor.services import RateLimited, check_rate_limit

from . import service
from .models import Coin, Post

logger = logging.getLogger("advisor")

MAX_TITLE = 80
MAX_BODY = 2000
MAX_NICK = 30


def _visitor(request):
    """匿名访客标识：优先请求头，退化为 IP（同一出口 NAT 视为同一人）。"""
    return (request.headers.get("X-Visitor-Id") or "").strip() or \
        (request.META.get("REMOTE_ADDR") or "anonymous")


def _limited(request):
    try:
        check_rate_limit(_visitor(request), request.META.get("REMOTE_ADDR"))
    except RateLimited as exc:
        resp = Response({"code": "RATE_LIMITED", "message": "操作过于频繁，请稍后再试"},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)
        resp["Retry-After"] = str(exc.retry_after)
        return resp
    return None


def _row(p, voted=False):
    return {
        "id": p.id, "university": p.university, "major": p.major,
        "category": p.category, "category_label": p.get_category_display(),
        "title": p.title, "body": p.body,
        "nickname": p.nickname or "匿名同学",
        "source_level": p.source_level,
        "coins": p.coins,
        "voted": voted,
        "created_at": p.created_at.strftime("%Y-%m-%d"),
    }


class PostCollection(APIView):
    def get(self, request):
        qs = Post.objects.filter(status=Post.STATUS_APPROVED)
        uni = (request.query_params.get("university") or "").strip()
        major = (request.query_params.get("major") or "").strip()
        category = (request.query_params.get("category") or "").strip()
        if uni:
            qs = qs.filter(university=uni)
        if major:
            qs = qs.filter(major=major)
        if category in dict(Post.CATEGORY_CHOICES):
            qs = qs.filter(category=category)
        # 关键词搜索：空格分词，多个词之间是“且”，每个词在标题/正文/院校/专业/昵称里任一处命中即可
        q = (request.query_params.get("q") or "").strip()[:50]
        for kw in q.split()[:5]:
            qs = qs.filter(Q(title__icontains=kw) | Q(body__icontains=kw)
                           | Q(university__icontains=kw) | Q(major__icontains=kw)
                           | Q(nickname__icontains=kw))
        if request.query_params.get("sort") == "hot":
            qs = qs.order_by("-coins", "-created_at")
        try:
            limit = min(int(request.query_params.get("limit") or 10), 30)
        except ValueError:
            limit = 10
        total = qs.count()
        page = list(qs[:limit])
        # 已投状态由服务端判定（同一访客），不依赖浏览器本地记录
        visitor = _visitor(request)
        voted_ids = set(Coin.objects.filter(visitor_id=visitor,
                                            post_id__in=[p.id for p in page])
                        .values_list("post_id", flat=True))
        rows = [_row(p, p.id in voted_ids) for p in page]
        return Response({"count": len(rows), "total": total,
                         "q": q, "results": rows})

    def post(self, request):
        resp = _limited(request)
        if resp:
            return resp

        data = request.data if isinstance(request.data, dict) else {}
        title = str(data.get("title") or "").strip()
        body = str(data.get("body") or "").strip()
        nick = str(data.get("nickname") or "").strip()
        university = str(data.get("university") or "").strip()
        major = str(data.get("major") or "").strip()
        category = str(data.get("category") or Post.CATEGORY_EXPERIENCE).strip()

        fields = {}
        if not title or len(title) > MAX_TITLE:
            fields["title"] = "标题需为 1–%d 字" % MAX_TITLE
        if not body or len(body) > MAX_BODY:
            fields["body"] = "正文需为 1–%d 字" % MAX_BODY
        if len(nick) > MAX_NICK:
            fields["nickname"] = "昵称最多 %d 字" % MAX_NICK
        if category not in dict(Post.CATEGORY_CHOICES):
            fields["category"] = "分类不合法"
        if fields:
            return Response({"code": "VALIDATION_ERROR", "fields": fields,
                             "message": "投稿内容不符合要求"},
                            status=status.HTTP_400_BAD_REQUEST)

        hit = security.detect_injection(title + " " + body)
        if hit.get("hit"):
            return Response({"code": "PROMPT_INJECTION",
                             "message": "正文包含可疑指令内容，已拒绝"},
                            status=status.HTTP_400_BAD_REQUEST)

        body, stats = security.redact_with_stats(body)
        post = Post.objects.create(
            university=university[:100], major=major[:100],
            category=category, title=title, body=body, nickname=nick,
            status=Post.STATUS_PENDING,
        )
        logger.info("contrib post=%s category=%s redacted=%s",
                    post.id, category, stats)
        return Response({"id": post.id, "status": post.status,
                         "message": "已提交，审核通过后会出现在论坛与相关院校的结果页",
                         "redacted": stats},
                        status=status.HTTP_201_CREATED)


class PostCoin(APIView):
    """投币：每人每帖 1 币；重复投币返回已投状态，不重复计数。"""

    def post(self, request, pk):
        resp = _limited(request)
        if resp:
            return resp
        post = Post.objects.filter(pk=pk, status=Post.STATUS_APPROVED).first()
        if not post:
            return Response({"code": "NOT_FOUND", "message": "投稿不存在或尚未通过审核"},
                            status=status.HTTP_404_NOT_FOUND)
        visitor = _visitor(request)
        try:
            _, created = Coin.objects.get_or_create(post=post, visitor_id=visitor)
        except IntegrityError:  # 并发双击：唯一约束兜底，视为已投
            created = False
        if created:
            Post.objects.filter(pk=post.pk).update(coins=F("coins") + 1)
            post.refresh_from_db()
        return Response({
            "id": post.id, "coins": post.coins, "created": created,
            "message": "已投 1 币" if created else "每人每帖只能投 1 币，感谢支持",
        })


class Leaderboard(APIView):
    """获币榜：按昵称聚合（无账号体系），只展示经验值，不产生任何特权。"""

    def get(self, request):
        rows = (Post.objects.filter(status=Post.STATUS_APPROVED)
                .values("nickname")
                .annotate(coins=Sum("coins"), posts=Count("id"))
                .filter(coins__gt=0)
                .order_by("-coins", "-posts")[:10])
        data = [{"nickname": r["nickname"] or "匿名同学",
                 "coins": r["coins"], "posts": r["posts"]} for r in rows]
        return Response({"count": len(data), "results": data})
