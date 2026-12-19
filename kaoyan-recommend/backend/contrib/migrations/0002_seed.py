"""示例投稿：三所学校各一条“已通过”的经验，用于演示来源等级与展示位置。

内容为示例数据，不是真实考生经验；正文刻意只谈准备方式，不写具体分数，
避免用户把投稿当成官方数据源。
"""
from django.db import migrations

SAMPLES = [
    {
        "university": "W大学", "major": "计算机技术",
        "nickname": "示例-上岸同学",
        "title": "专业课二战复习节奏：先把历年真题按题型拆开",
        "body": "我第一年败在专业课上，第二年把历年真题按题型拆成四类，每类只保留最典型的题反复做，"
                "最后一个月只复盘错题。复试前把项目经历写成三句话的版本，老师追问时不容易乱。"
                "具体分数与线以官网公告为准，这里只讲准备方式。",
    },
    {
        "university": "Z大学", "major": "计算机科学与技术",
        "nickname": "示例-跨考同学",
        "title": "跨考时间表：七月前补完数学，九月开始专业课",
        "body": "跨考最怕的是两头都学一半。我的做法是七月前把数学一轮过完，九月起每天固定两小时专业课，"
                "其余时间给英语和政治。复试材料提前一个月准备，成绩单和证明材料一次备齐。",
    },
    {
        "university": "Y大学", "major": "软件工程",
        "nickname": "示例-在职考生",
        "title": "在职备考怎么安排：把整块时间留给专业课",
        "body": "在职只有晚上和周末，我把整块时间全部给专业课和数学，碎片时间只背单词和政治。"
                "每周留半天做整套模拟，训练连续三小时的注意力。分数线请以官网为准。",
    },
]


def seed(apps, schema_editor):
    Post = apps.get_model("contrib", "Post")
    for item in SAMPLES:
        Post.objects.get_or_create(title=item["title"], defaults=dict(
            university=item["university"], major=item["major"],
            body=item["body"], nickname=item["nickname"],
            status="approved",
        ))


def unseed(apps, schema_editor):
    Post = apps.get_model("contrib", "Post")
    Post.objects.filter(title__in=[s["title"] for s in SAMPLES]).delete()


class Migration(migrations.Migration):

    dependencies = [("contrib", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
