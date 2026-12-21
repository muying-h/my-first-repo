"""创建/重置审核员账号：python manage.py create_reviewer <用户名> [密码]

只创建 is_staff 账号（能登录审核台），不创建超级用户；不传密码时交互输入。
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "创建或重置审核员账号（is_staff=True）"

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("password", nargs="?")

    def handle(self, *args, **options):
        username = options["username"]
        password = options.get("password")
        if not password:
            from getpass import getpass
            password = getpass("密码：")
            if getpass("再输一次：") != password:
                raise SystemExit("两次密码不一致")
        if len(password) < 8:
            raise SystemExit("密码至少 8 位")
        User = get_user_model()
        user, created = User.objects.get_or_create(username=username)
        user.is_staff = True
        user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(
            "%s审核员 %s（可在 /review 登录审核）" % ("已创建" if created else "已重置",
                                              username)))
