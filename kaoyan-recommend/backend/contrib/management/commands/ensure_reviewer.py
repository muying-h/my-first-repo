"""首次启动时自动准备演示审核员账号（幂等）。

已有任意审核员（is_staff）则不改动；没有则创建 reviewer / Kaoyan@2026。
可用环境变量 KAOYAN_REVIEWER_PASSWORD 覆盖默认密码。
需要改账号或密码：python manage.py create_reviewer <用户名> [密码]
"""
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

DEFAULT_USERNAME = "reviewer"
DEFAULT_PASSWORD = "Kaoyan@2026"


class Command(BaseCommand):
    help = "幂等创建演示审核员账号（已有审核员则跳过）"

    def handle(self, *args, **options):
        User = get_user_model()
        existing = list(User.objects.filter(is_staff=True)
                        .values_list("username", flat=True))
        if existing:
            self.stdout.write("审核员账号已存在：%s（重置密码：python manage.py "
                              "create_reviewer <用户名> <密码>）" % "、".join(existing))
            return
        password = os.environ.get("KAOYAN_REVIEWER_PASSWORD") or DEFAULT_PASSWORD
        user = User.objects.create_user(DEFAULT_USERNAME, password=password)
        user.is_staff = True
        user.save()
        self.stdout.write(self.style.SUCCESS(
            "已自动创建演示审核员：%s / %s（可在 /review 登录审核；"
            "正式使用请用 create_reviewer 改密码）" % (DEFAULT_USERNAME, password)))
