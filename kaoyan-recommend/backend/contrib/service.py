"""投稿的读写与检索侧接口（展示用，不参与判定）。"""
from django.utils import timezone

from .models import Post, Report


def related_posts(university, major, limit=3):
    """取某院校-专业的已通过投稿；先精确匹配，再退到同院校的通用经验。"""
    base = Post.objects.filter(status=Post.STATUS_APPROVED)
    rows = list(base.filter(university=university, major=major)[:limit])
    if len(rows) < limit and university:
        more = base.filter(university=university).exclude(
            major=major)[:limit - len(rows)]
        rows += list(more)
    if len(rows) < limit:
        rows += list(base.filter(university="")[:limit - len(rows)])
    return [{
        "id": p.id,
        "title": p.title,
        "body": p.body,
        "nickname": p.nickname or "匿名同学",
        "source_level": p.source_level,
        "created_at": p.created_at.strftime("%Y-%m-%d"),
        "note": "仅作经验参考，未参与本次判定",
    } for p in rows]


def approve(post, note="", reviewer=""):
    post.status = Post.STATUS_APPROVED
    post.review_note = note
    post.reviewed_by = reviewer
    post.reviewed_at = timezone.now()
    post.save(update_fields=["status", "review_note", "reviewed_by", "reviewed_at"])
    return post


def reject(post, note="", reviewer=""):
    now = timezone.now()
    # 研币阶段规则：帖子被驳回/下架后，投过的研币原路退回（删除投币记录并清零计数），
    # 投币者若再次遇到该帖重新通过审核，可重新投币；退币数记入 refunded_coins 供审计。
    refunded = 0
    if post.status == Post.STATUS_APPROVED and post.coins > 0:
        refunded = post.coins
        post.coin_records.all().delete()
        post.coins = 0
    post.status = Post.STATUS_REJECTED
    post.review_note = note
    post.reviewed_by = reviewer
    post.reviewed_at = now
    post.refunded_coins = post.refunded_coins + refunded
    post.save(update_fields=["status", "review_note", "reviewed_by", "reviewed_at",
                             "coins", "refunded_coins"])
    # 该帖的待处理举报随驳回一并结案，处理人与时间留痕
    post.reports.filter(status=Report.STATUS_OPEN).update(
        status=Report.STATUS_HANDLED, handled_by=reviewer, handled_at=now)
    return post
