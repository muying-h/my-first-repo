from django.contrib import admin

from . import service
from .models import Post


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "university", "major", "nickname",
                    "coins", "status", "reviewed_by", "created_at", "reviewed_at")
    list_filter = ("status", "category", "university")
    search_fields = ("title", "body", "nickname")
    actions = ("mark_approved", "mark_rejected")

    @admin.action(description="通过所选投稿（通过后才展示在结果页）")
    def mark_approved(self, request, queryset):
        for post in queryset:
            service.approve(post, note="管理员批量通过",
                            reviewer=request.user.get_username())
        self.message_user(request, "已通过 %d 条" % queryset.count())

    @admin.action(description="驳回所选投稿")
    def mark_rejected(self, request, queryset):
        for post in queryset:
            service.reject(post, note="管理员批量驳回",
                           reviewer=request.user.get_username())
        self.message_user(request, "已驳回 %d 条" % queryset.count())
