"""投稿与论坛接口：投稿（待审核）、已通过列表、投币、获币榜。

与评估任务共用同一套防护：注入检测、PII 脱敏、按访客限流。
论坛内容**不进入检索、不参与判定**，只作为“经验展示”，边界由实验13 的三道检查保证。
"""
import logging

from django.contrib.auth import authenticate
from django.core.cache import cache
from django.db import IntegrityError
from django.db.models import Count, F, Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.authentication import TokenAuthentication
from rest_framework.authtoken.models import Token
from rest_framework.response import Response
from rest_framework.views import APIView

from advisor import security
from advisor.services import RateLimited, check_rate_limit

from . import service
from .models import Coin, Feedback, Post, Report, SameQuestion

logger = logging.getLogger("advisor")

MAX_TITLE = 80
MAX_BODY = 2000
MAX_NICK = 30


def _visitor(request):
    """匿名访客标识：优先请求头，退化为 IP（同一出口 NAT 视为同一人）。"""
    return (request.headers.get("X-Visitor-Id") or "").strip() or \
        (request.META.get("REMOTE_ADDR") or "anonymous")


def _admin_from_token(request):
    """识别请求是否携带审核员 Token：用于禁止审核员账号投稿（避免自己审自己）。"""
    auth = request.headers.get("Authorization") or ""
    if not auth.startswith("Token "):
        return None
    token = Token.objects.filter(key=auth.split(" ", 1)[1].strip()) \
        .select_related("user").first()
    if token and token.user.is_staff:
        return token.user
    return None


def _limited(request):
    try:
        check_rate_limit(_visitor(request), request.META.get("REMOTE_ADDR"))
    except RateLimited as exc:
        resp = Response({"code": "RATE_LIMITED", "message": "操作过于频繁，请稍后再试"},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)
        resp["Retry-After"] = str(exc.retry_after)
        return resp
    return None


def _row(p, voted=False, asked=False):
    return {
        "id": p.id, "university": p.university, "major": p.major,
        "category": p.category, "category_label": p.get_category_display(),
        "title": p.title, "body": p.body,
        "nickname": p.nickname or "匿名同学",
        "source_level": p.source_level,
        "coins": p.coins,
        "voted": voted,
        "asks": p.asks,
        "asked": asked,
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
        sort = request.query_params.get("sort")
        if sort == "hot":
            qs = qs.order_by("-coins", "-created_at")
        elif sort == "asked":
            qs = qs.order_by("-asks", "-created_at")
        try:
            limit = min(int(request.query_params.get("limit") or 10), 30)
        except ValueError:
            limit = 10
        total = qs.count()
        page = list(qs[:limit])
        # 已投/已同问状态由服务端判定（同一访客），不依赖浏览器本地记录
        visitor = _visitor(request)
        ids = [p.id for p in page]
        voted_ids = set(Coin.objects.filter(visitor_id=visitor, post_id__in=ids)
                        .values_list("post_id", flat=True))
        asked_ids = set(SameQuestion.objects.filter(visitor_id=visitor,
                                                    post_id__in=ids)
                        .values_list("post_id", flat=True))
        rows = [_row(p, p.id in voted_ids, p.id in asked_ids) for p in page]
        return Response({"count": len(rows), "total": total,
                         "q": q, "results": rows})

    def post(self, request):
        # 职责分离：审核员账号只负责审核，不能投稿，避免“自己投稿自己通过”
        if _admin_from_token(request):
            return Response({"code": "FORBIDDEN",
                             "message": "审核员账号不能投稿，请退出审核员登录后再以匿名身份投稿"},
                            status=status.HTTP_403_FORBIDDEN)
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


class PostSameQuestion(APIView):
    """同问：每人每帖 1 次，只聚合展示“多少人也在关心这条经验”。"""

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
            _, created = SameQuestion.objects.get_or_create(post=post,
                                                            visitor_id=visitor)
        except IntegrityError:
            created = False
        if created:
            Post.objects.filter(pk=post.pk).update(asks=F("asks") + 1)
            post.refresh_from_db()
        return Response({
            "id": post.id, "asks": post.asks, "created": created,
            "message": "已标记同问" if created else "每人每帖只能点 1 次同问",
        })


class PostReport(APIView):
    """举报：每人每帖 1 次，只入库待管理员处置，不自动下架。"""

    def post(self, request, pk):
        resp = _limited(request)
        if resp:
            return resp
        post = Post.objects.filter(pk=pk, status=Post.STATUS_APPROVED).first()
        if not post:
            return Response({"code": "NOT_FOUND", "message": "投稿不存在或尚未通过审核"},
                            status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        reason = str(data.get("reason") or "").strip()
        detail = str(data.get("detail") or "").strip()[:200]
        if reason not in dict(Report.REASON_CHOICES):
            return Response({"code": "VALIDATION_ERROR", "message": "请选择举报原因"},
                            status=status.HTTP_400_BAD_REQUEST)
        # 举报说明同样先脱敏再入库，避免把隐私写进举报记录
        if detail:
            detail, _ = security.redact_with_stats(detail)
        visitor = _visitor(request)
        try:
            _, created = Report.objects.get_or_create(
                post=post, visitor_id=visitor,
                defaults={"reason": reason, "detail": detail})
        except IntegrityError:
            created = False
        return Response({
            "id": post.id, "created": created,
            "message": ("举报已提交，管理员会在审核台处理" if created
                        else "每人每帖只能举报 1 次，已收到你的举报"),
        })


def _top_contributors(limit=10):
    """获币榜前 N：按昵称聚合（无账号体系），只展示，不产生特权。"""
    rows = (Post.objects.filter(status=Post.STATUS_APPROVED)
            .exclude(nickname="")
            .values("nickname")
            .annotate(coins=Sum("coins"), posts=Count("id"))
            .filter(coins__gt=0)
            .order_by("-coins", "-posts")[:limit])
    return [{"rank": i + 1, "nickname": r["nickname"],
             "coins": r["coins"], "posts": r["posts"]} for i, r in enumerate(rows)]


class Leaderboard(APIView):
    """获币榜：按昵称聚合（无账号体系），只展示经验值，不产生任何特权。"""

    def get(self, request):
        data = [{"nickname": r["nickname"], "coins": r["coins"], "posts": r["posts"]}
                for r in _top_contributors(10)]
        return Response({"count": len(data), "results": data})


class MyCoins(APIView):
    """我的研币：投出按本机访客标识统计，收到按昵称统计（无账号体系）。"""

    def get(self, request):
        visitor = _visitor(request)
        given = Coin.objects.filter(visitor_id=visitor).count()
        nick = (request.query_params.get("nickname") or "").strip()[:MAX_NICK]
        received, posts, rank = 0, 0, None
        if nick:
            row = (Post.objects.filter(status=Post.STATUS_APPROVED, nickname=nick)
                   .aggregate(coins=Sum("coins"), posts=Count("id")))
            received = row["coins"] or 0
            posts = row["posts"] or 0
            for item in _top_contributors(10):
                if item["nickname"] == nick:
                    rank = item["rank"]
                    break
        return Response({
            "given": given,
            "nickname": nick,
            "received": received,
            "posts": posts,
            "top_rank": rank,
            "note": "无账号体系：投出按本机访客标识统计，收到按投稿昵称统计；换浏览器或改昵称会变化",
        })


def _feedback_row(f):
    return {
        "id": f.id, "category": f.category, "category_label": f.get_category_display(),
        "content": f.content, "nickname": f.nickname or "匿名同学",
        "from_top": f.from_top, "top_rank": f.top_rank,
        "status": f.status, "status_label": f.get_status_display(),
        "admin_note": f.admin_note, "handled_by": f.handled_by,
        "created_at": f.created_at.strftime("%Y-%m-%d %H:%M"),
        "handled_at": f.handled_at.strftime("%Y-%m-%d %H:%M") if f.handled_at else "",
    }


class FeedbackCollection(APIView):
    """意见台：匿名提交建议；公开只展示“已采纳”的建议，形成闭环。"""

    def get(self, request):
        rows = [{"id": f.id, "category": f.category,
                 "category_label": f.get_category_display(),
                 "content": f.content, "admin_note": f.admin_note,
                 "handled_at": f.handled_at.strftime("%Y-%m-%d") if f.handled_at else ""}
                for f in Feedback.objects.filter(status=Feedback.STATUS_ADOPTED)[:20]]
        return Response({"count": len(rows), "results": rows})

    def post(self, request):
        resp = _limited(request)
        if resp:
            return resp
        data = request.data if isinstance(request.data, dict) else {}
        category = str(data.get("category") or Feedback.CATEGORY_CHOICES[0][0]).strip()
        content = str(data.get("content") or "").strip()
        nick = str(data.get("nickname") or "").strip()
        if category not in dict(Feedback.CATEGORY_CHOICES):
            return Response({"code": "VALIDATION_ERROR", "message": "建议分类不合法"},
                            status=status.HTTP_400_BAD_REQUEST)
        if not content or len(content) > 1000:
            return Response({"code": "VALIDATION_ERROR", "message": "建议内容需为 1–1000 字"},
                            status=status.HTTP_400_BAD_REQUEST)
        if len(nick) > MAX_NICK:
            return Response({"code": "VALIDATION_ERROR",
                             "message": "昵称最多 %d 字" % MAX_NICK},
                            status=status.HTTP_400_BAD_REQUEST)
        hit = security.detect_injection(content + " " + nick)
        if hit.get("hit"):
            return Response({"code": "PROMPT_INJECTION",
                             "message": "建议内容包含可疑指令，已拒绝"},
                            status=status.HTTP_400_BAD_REQUEST)
        content, stats = security.redact_with_stats(content)
        if nick:
            nick, _ = security.redact_with_stats(nick)
        from_top, top_rank = False, None
        if nick:
            for row in _top_contributors(10):
                if row["nickname"] == nick:
                    from_top, top_rank = True, row["rank"]
                    break
        fb = Feedback.objects.create(
            category=category, content=content, nickname=nick,
            from_top=from_top, top_rank=top_rank)
        logger.info("contrib feedback id=%s from_top=%s rank=%s redacted=%s",
                    fb.id, from_top, top_rank, stats)
        msg = "建议已提交，管理员会在审核台查看"
        if from_top:
            msg += "；已标记为获币榜作者优先建议（仅昵称匹配，未实名核验）"
        return Response({"id": fb.id, "status": fb.status, "from_top": from_top,
                         "top_rank": top_rank, "message": msg, "redacted": stats},
                        status=status.HTTP_201_CREATED)


# ---------------- 审核台：管理员登录与审核 ----------------
# 普通用户仍然匿名（访客标识），只有审核需要账号：审核动作必须能追到具体的人。
# 认证用 DRF Token：登录成功发 token，前端放 localStorage，请求带 Authorization: Token xxx。
LOGIN_LIMIT = 10


class AdminLogin(APIView):
    authentication_classes = []

    def post(self, request):
        ip = request.META.get("REMOTE_ADDR") or "unknown"
        key = "contrib:login:%s" % ip
        if cache.add(key, 1, 60):
            count = 1
        else:
            try:
                count = cache.incr(key)
            except ValueError:
                cache.set(key, 1, 60)
                count = 1
        if count > LOGIN_LIMIT:
            return Response({"code": "RATE_LIMITED",
                             "message": "登录尝试过于频繁，请稍后再试"},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)

        data = request.data if isinstance(request.data, dict) else {}
        username = str(data.get("username") or "").strip()
        password = str(data.get("password") or "")
        user = authenticate(request, username=username, password=password)
        if user is None:
            logger.warning("contrib admin login failed user=%s ip=%s", username, ip)
            return Response({"code": "LOGIN_FAILED",
                             "message": "用户名或密码不正确"},
                            status=status.HTTP_401_UNAUTHORIZED)
        if not user.is_staff:
            return Response({"code": "FORBIDDEN",
                             "message": "该账号没有审核权限"},
                            status=status.HTTP_403_FORBIDDEN)
        token, _ = Token.objects.get_or_create(user=user)
        logger.info("contrib admin login user=%s ip=%s", user.get_username(), ip)
        return Response({"token": token.key, "username": user.get_username()})


def _admin_error(request):
    if not request.user or not request.user.is_authenticated:
        return Response({"code": "UNAUTHENTICATED",
                         "message": "请先登录管理员账号"},
                        status=status.HTTP_401_UNAUTHORIZED)
    if not request.user.is_staff:
        return Response({"code": "FORBIDDEN", "message": "该账号没有审核权限"},
                        status=status.HTTP_403_FORBIDDEN)
    return None


def _admin_row(p):
    open_reports = list(p.reports.filter(status=Report.STATUS_OPEN)[:5])
    return {
        "id": p.id, "university": p.university, "major": p.major,
        "category": p.category, "category_label": p.get_category_display(),
        "title": p.title, "body": p.body,
        "nickname": p.nickname or "匿名同学",
        "status": p.status, "status_label": p.get_status_display(),
        "review_note": p.review_note, "reviewed_by": p.reviewed_by,
        "coins": p.coins, "asks": p.asks, "refunded_coins": p.refunded_coins,
        "report_count": p.reports.filter(status=Report.STATUS_OPEN).count(),
        "reports": [{"reason": r.reason, "reason_label": r.get_reason_display(),
                     "detail": r.detail,
                     "created_at": r.created_at.strftime("%Y-%m-%d %H:%M")}
                    for r in open_reports],
        "created_at": p.created_at.strftime("%Y-%m-%d %H:%M"),
        "reviewed_at": (p.reviewed_at.strftime("%Y-%m-%d %H:%M")
                        if p.reviewed_at else ""),
    }


class AdminLogout(APIView):
    authentication_classes = [TokenAuthentication]

    def post(self, request):
        if request.user and request.user.is_authenticated:
            Token.objects.filter(user=request.user).delete()
        return Response({"message": "已退出登录"})


class AdminPosts(APIView):
    authentication_classes = [TokenAuthentication]

    def get(self, request):
        err = _admin_error(request)
        if err:
            return err
        wanted = (request.query_params.get("status") or Post.STATUS_PENDING).strip()
        qs = Post.objects.all()
        if wanted in dict(Post.STATUS_CHOICES):
            qs = qs.filter(status=wanted)
        rows = [_admin_row(p) for p in qs[:50]]
        counts = {key: Post.objects.filter(status=key).count()
                  for key in dict(Post.STATUS_CHOICES)}
        counts["open_reports"] = Report.objects.filter(
            status=Report.STATUS_OPEN).count()
        return Response({"count": len(rows), "counts": counts, "results": rows})


class AdminReview(APIView):
    authentication_classes = [TokenAuthentication]

    def post(self, request, pk):
        err = _admin_error(request)
        if err:
            return err
        post = Post.objects.filter(pk=pk).first()
        if not post:
            return Response({"code": "NOT_FOUND", "message": "投稿不存在"},
                            status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        action = str(data.get("action") or "").strip()
        note = str(data.get("note") or "").strip()[:200]
        reviewer = request.user.get_username()
        if action == "approve":
            service.approve(post, note=note, reviewer=reviewer)
        elif action == "reject":
            if not note:
                return Response({"code": "VALIDATION_ERROR",
                                 "message": "驳回请填写原因"},
                                status=status.HTTP_400_BAD_REQUEST)
            service.reject(post, note=note, reviewer=reviewer)
        else:
            return Response({"code": "VALIDATION_ERROR",
                             "message": "action 只能是 approve 或 reject"},
                            status=status.HTTP_400_BAD_REQUEST)
        logger.info("contrib review id=%s action=%s reviewer=%s",
                    post.id, action, reviewer)
        return Response(_admin_row(post))


class AdminFeedback(APIView):
    """审核台 · 意见台：管理员查看用户建议与处理留痕。"""

    authentication_classes = [TokenAuthentication]

    def get(self, request):
        err = _admin_error(request)
        if err:
            return err
        wanted = (request.query_params.get("status") or "").strip()
        qs = Feedback.objects.all()
        if wanted in dict(Feedback.STATUS_CHOICES):
            qs = qs.filter(status=wanted)
        rows = [_feedback_row(f) for f in qs[:50]]
        counts = {key: Feedback.objects.filter(status=key).count()
                  for key in dict(Feedback.STATUS_CHOICES)}
        counts["total"] = Feedback.objects.count()
        return Response({"count": len(rows), "counts": counts, "results": rows})


class AdminFeedbackHandle(APIView):
    """审核台 · 意见台：标记已阅/已采纳/不采纳，记录处理人、时间与说明。"""

    authentication_classes = [TokenAuthentication]

    def post(self, request, pk):
        err = _admin_error(request)
        if err:
            return err
        fb = Feedback.objects.filter(pk=pk).first()
        if not fb:
            return Response({"code": "NOT_FOUND", "message": "建议不存在"},
                            status=status.HTTP_404_NOT_FOUND)
        data = request.data if isinstance(request.data, dict) else {}
        new_status = str(data.get("status") or "").strip()
        note = str(data.get("note") or "").strip()[:200]
        if new_status not in dict(Feedback.STATUS_CHOICES) or new_status == Feedback.STATUS_NEW:
            return Response({"code": "VALIDATION_ERROR",
                             "message": "status 只能是 read / adopted / rejected"},
                            status=status.HTTP_400_BAD_REQUEST)
        if new_status == Feedback.STATUS_REJECTED and not note:
            return Response({"code": "VALIDATION_ERROR",
                             "message": "不采纳请填写说明"},
                            status=status.HTTP_400_BAD_REQUEST)
        fb.status = new_status
        fb.admin_note = note
        fb.handled_by = request.user.get_username()
        fb.handled_at = timezone.now()
        fb.save(update_fields=["status", "admin_note", "handled_by", "handled_at"])
        logger.info("contrib feedback handle id=%s status=%s admin=%s",
                    fb.id, new_status, fb.handled_by)
        return Response(_feedback_row(fb))
