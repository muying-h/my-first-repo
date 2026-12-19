"""实验12 扩展：投稿式经验库（社区化的“证据层扩展”）。

设计边界（与报告 4.8 的证据分层一致）：
- 投稿是**非权威来源**，只用于展示“别人怎么准备”，不参与任何判定；
- 结论里的数字只能来自官方资料，投稿正文里的数字不会被引用（模型看不到投稿）；
- 无账号体系：作者只留昵称，不采集联系方式；投稿先入库为 pending，人工审核后才可展示；
- 与贴吧的区别：有署名、有审核状态、有来源等级，错了能找到提交人与审核记录。
"""
from django.db import models


class Post(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "待审核"),
        (STATUS_APPROVED, "已通过"),
        (STATUS_REJECTED, "已驳回"),
    ]

    SOURCE_LEVEL = "用户投稿"

    university = models.CharField(max_length=100, blank=True, verbose_name="院校")
    major = models.CharField(max_length=100, blank=True, verbose_name="专业")
    title = models.CharField(max_length=80, verbose_name="标题")
    body = models.TextField(max_length=2000, verbose_name="正文")
    nickname = models.CharField(max_length=30, blank=True, verbose_name="昵称")
    source_level = models.CharField(max_length=20, default=SOURCE_LEVEL,
                                    verbose_name="来源等级")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES,
                              default=STATUS_PENDING, verbose_name="状态")
    review_note = models.CharField(max_length=200, blank=True, verbose_name="审核意见")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["university", "major", "status"])]

    def __str__(self):
        return "%s(%s)" % (self.title, self.status)
