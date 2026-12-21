"""投稿的读写与检索侧接口（展示用，不参与判定）。"""
from django.utils import timezone

from .models import Post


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
    post.status = Post.STATUS_REJECTED
    post.review_note = note
    post.reviewed_by = reviewer
    post.reviewed_at = timezone.now()
    post.save(update_fields=["status", "review_note", "reviewed_by", "reviewed_at"])
    return post
