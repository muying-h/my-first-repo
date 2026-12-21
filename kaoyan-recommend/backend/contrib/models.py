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

    CATEGORY_EXPERIENCE = "experience"
    CATEGORY_INTERVIEW = "interview"
    CATEGORY_MATERIAL = "material"
    CATEGORY_CHOICES = [
        (CATEGORY_EXPERIENCE, "上岸经验"),
        (CATEGORY_INTERVIEW, "复试内容"),
        (CATEGORY_MATERIAL, "资料共享"),
    ]

    university = models.CharField(max_length=100, blank=True, verbose_name="院校")
    category = models.CharField(max_length=12, choices=CATEGORY_CHOICES,
                                default=CATEGORY_EXPERIENCE, verbose_name="分类")
    coins = models.IntegerField(default=0, verbose_name="获币数")
    asks = models.IntegerField(default=0, verbose_name="同问数")
    refunded_coins = models.IntegerField(default=0, verbose_name="已退研币")
    major = models.CharField(max_length=100, blank=True, verbose_name="专业")
    title = models.CharField(max_length=80, verbose_name="标题")
    body = models.TextField(max_length=2000, verbose_name="正文")
    nickname = models.CharField(max_length=30, blank=True, verbose_name="昵称")
    source_level = models.CharField(max_length=20, default=SOURCE_LEVEL,
                                    verbose_name="来源等级")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES,
                              default=STATUS_PENDING, verbose_name="状态")
    review_note = models.CharField(max_length=200, blank=True, verbose_name="审核意见")
    reviewed_by = models.CharField(max_length=64, blank=True, default="",
                                   verbose_name="审核人")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["university", "major", "status"])]

    def __str__(self):
        return "%s(%s)" % (self.title, self.status)


class Coin(models.Model):
    """投币记录：一个访客对一条投稿只能投 1 币，服务端唯一约束去重。

    设计边界：币只表示“这条经验对我有用”，不可兑换、不可提现、不影响任何判定；
    作者没有账号，获币数按昵称聚合，只做展示，不产生等级特权。
    """

    post = models.ForeignKey(Post, on_delete=models.CASCADE,
                             related_name="coin_records", verbose_name="投稿")
    visitor_id = models.CharField(max_length=64, verbose_name="访客标识")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("post", "visitor_id")]
        ordering = ["-created_at"]

    def __str__(self):
        return "coin(%s,%s)" % (self.post_id, self.visitor_id[:8])


class SameQuestion(models.Model):
    """同问记录：一个访客对一条已通过投稿只能点 1 次“我也想问”。

    只做聚合展示（按同问数排序），不产生资金、不带来特权、不参与判定。
    """

    post = models.ForeignKey(Post, on_delete=models.CASCADE,
                             related_name="same_questions", verbose_name="投稿")
    visitor_id = models.CharField(max_length=64, verbose_name="访客标识")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("post", "visitor_id")]
        ordering = ["-created_at"]

    def __str__(self):
        return "ask(%s,%s)" % (self.post_id, self.visitor_id[:8])


class Report(models.Model):
    """举报记录：一个访客对同一条投稿只能举报一次，由管理员在审核台处置。

    举报只针对已通过投稿；被举报内容不自动下架，必须由管理员填写原因后驳回，
    处置结果记入 handled_by / handled_at，与审核留痕一致。
    """

    REASON_CHOICES = [
        ("spam", "广告/引流"),
        ("abuse", "攻击/辱骂"),
        ("privacy", "泄露隐私"),
        ("false", "虚假信息"),
        ("other", "其他"),
    ]
    STATUS_OPEN = "open"
    STATUS_HANDLED = "handled"
    STATUS_CHOICES = [
        (STATUS_OPEN, "待处理"),
        (STATUS_HANDLED, "已处理"),
    ]

    post = models.ForeignKey(Post, on_delete=models.CASCADE,
                             related_name="reports", verbose_name="投稿")
    visitor_id = models.CharField(max_length=64, verbose_name="访客标识")
    reason = models.CharField(max_length=12, choices=REASON_CHOICES,
                              verbose_name="举报原因")
    detail = models.CharField(max_length=200, blank=True, verbose_name="补充说明")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES,
                              default=STATUS_OPEN, verbose_name="处理状态")
    handled_by = models.CharField(max_length=64, blank=True, default="",
                                  verbose_name="处理人")
    created_at = models.DateTimeField(auto_now_add=True)
    handled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("post", "visitor_id")]
        ordering = ["-created_at"]

    def __str__(self):
        return "report(%s,%s,%s)" % (self.post_id, self.reason, self.status)
