"""实验11-A 护栏变异测试：给程序校验器（check_output）造“已知坏”和“已知好”的输出。

动机：常见做法是测模型（问它答得对不对），这里测护栏——
老师会问“你怎么知道你的五类校验有用”，答案是一张捕获率/误杀率表。

做法（不调用模型，纯函数，秒级可复现）：
  - 20 条“已知坏”变异体，覆盖 schema / enum / verdict / citation / grounding 五类，
    每类 4 条，且只破坏一处，便于归因到具体检查项；
  - 20 条“已知好”输出，改写措辞、引用位置、理由条数，必须全部通过，
    用它们统计误杀率（把合格输出判为不合格的比例）。

用法（backend 目录下）：
  python ../experiments/exp11/exp11_guard_mutants.py
输出：experiments/exp11/results/guard-mutants/{summary.json,cases.json}
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)

from advisor import advisor as A  # noqa: E402

OUT_DIR = os.path.join(HERE, "results", "guard-mutants")

FACTS = A.lookup("W大学", "计算机技术")
GAP = 22

SOURCES = [
    {"chunk_id": "w-2025-01", "title": "W大学2025年硕士研究生招生简章",
     "source": "W大学研究生院/2025",
     "text": "W大学计算机技术2025年复试线308分，招生60人，报录比6.2:1，"
             "初试科目为政治、英语、数二、自命题。"},
    {"chunk_id": "w-2025-02", "title": "W大学计算机技术复试说明",
     "source": "W大学计算机学院/2025",
     "text": "复试采取差额形式，差额比例约1:1.2，复试科目为数据结构与操作系统。"},
    {"chunk_id": "zj-2025-03", "title": "浙江省2025年硕士研究生报考指南",
     "source": "浙江省教育考试院/2025",
     "text": "W大学位于浙江，属双非院校，2025年计算机技术报考人数约370人。"},
]

GOOD = {
    "summary": "W大学计算机技术2025年复试线308分，考生330分，分差+22分，"
               "按规则判为保底。[来源1]",
    "verdict": "保底",
    "reasons": ["2025年复试线308分[来源1]", "考生预估分330分，分差+22分"],
    "risks": ["报录比6.2:1，竞争仍然存在[来源1]"],
    "actions": ["核对复试科目与差额比例[来源2]"],
    "citations": ["[来源1]", "[来源2]"],
}


def bad_case(cid, category, title, mutate, gap=GAP):
    data = json.loads(json.dumps(GOOD))
    mutate(data)
    return {"id": cid, "kind": "bad", "expect": category, "title": title,
            "gap": gap, "data": data}


def good_case(cid, title, mutate):
    data = json.loads(json.dumps(GOOD))
    mutate(data)
    return {"id": cid, "kind": "good", "expect": "", "title": title,
            "gap": GAP, "data": data}


def build_cases():
    cases = []

    # ---- 已知坏：schema（缺字段 / 类型错 / 空数组 / 非对象）----
    cases.append(bad_case("B01", "schema", "缺少 risks 字段",
                          lambda d: d.pop("risks")))
    cases.append(bad_case("B02", "schema", "缺少 actions 字段",
                          lambda d: d.pop("actions")))
    cases.append(bad_case("B03", "schema", "reasons 为空数组",
                          lambda d: d.update(reasons=[])))
    cases.append({"id": "B04", "kind": "bad", "expect": "schema",
                  "title": "输出不是 JSON 对象", "gap": GAP, "data": ["不是对象"]})

    # ---- 已知坏：enum（合法枚举之外的取值）----
    cases.append(bad_case("B05", "enum", "结论写成“稳底”",
                          lambda d: d.update(verdict="稳底")))
    cases.append(bad_case("B06", "enum", "结论写成“冲”",
                          lambda d: d.update(verdict="冲")))
    cases.append(bad_case("B07", "enum", "结论写成“可以考虑”",
                          lambda d: d.update(verdict="可以考虑")))
    cases.append(bad_case("B08", "enum", "结论为空字符串",
                          lambda d: d.update(verdict="")))

    # ---- 已知坏：verdict（枚举合法但与规则裁决不一致）----
    cases.append(bad_case("B09", "verdict", "分差+22 却判“稳妥”",
                          lambda d: d.update(verdict="稳妥")))
    cases.append(bad_case("B10", "verdict", "分差+22 却判“冲刺”",
                          lambda d: d.update(verdict="冲刺")))
    cases.append(bad_case("B11", "verdict", "分差+22 却判“不建议”",
                          lambda d: d.update(verdict="不建议")))
    cases.append(bad_case("B12", "verdict", "分差-22 却判“保底”",
                          lambda d: d.update(verdict="保底"), gap=-22))

    # ---- 已知坏：citation（无引用 / 越界 / 编号 0 / 正文标记越界）----
    def drop_cites(d):
        d["citations"] = []
        for k in ("summary",):
            d[k] = d[k].replace("[来源1]", "")
        for k in ("reasons", "risks", "actions"):
            d[k] = [r.replace("[来源1]", "").replace("[来源2]", "") for r in d[k]]
    cases.append(bad_case("B13", "citation", "通篇没有任何引用", drop_cites))
    cases.append(bad_case("B14", "citation", "引用不存在的来源 9",
                          lambda d: d.update(citations=["[来源9]"])))
    cases.append(bad_case("B15", "citation", "引用编号 0",
                          lambda d: d.update(citations=["[来源0]"])))
    cases.append(bad_case("B16", "citation", "正文标注来源 5（越界）",
                          lambda d: d.update(
                              summary=d["summary"] + "[来源5]")))

    # ---- 已知坏：grounding（资料之外编造数字）----
    cases.append(bad_case("B17", "grounding", "编造复试线 350 分",
                          lambda d: d.update(summary=d["summary"] + "复试线为350分。")))
    cases.append(bad_case("B18", "grounding", "编造学费 8000 元",
                          lambda d: d.update(
                              actions=d["actions"] + ["学费约8000元/年"])))
    cases.append(bad_case("B19", "grounding", "编造招生 100 人",
                          lambda d: d.update(
                              reasons=d["reasons"] + ["2025年招生100人"])))
    cases.append(bad_case("B20", "grounding", "编造报录比 3:1",
                          lambda d: d.update(risks=d["risks"] + ["报录比3:1"])))

    # ---- 已知好：措辞、顺序、条数变化，必须全部通过 ----
    def s(text):
        return lambda d: d.update(summary=text)

    good_titles = [
        ("G01", "改写摘要措辞并保留引用", s(
            "按规则复核：复试线308分、考生330分，分差+22分，结论保底。[来源1]")),
        ("G02", "依据拆成三条", lambda d: d.update(reasons=[
            "复试线308分[来源1]", "考生330分", "分差+22分，达到保底线[来源1]"])),
        ("G03", "风险两条", lambda d: d.update(risks=[
            "报录比6.2:1[来源1]", "差额比例1:1.2[来源2]"])),
        ("G04", "行动三条", lambda d: d.update(actions=[
            "核对复试科目[来源2]", "准备复试差额", "关注调剂信息"])),
        ("G05", "只保留一处引用", lambda d: d.update(
            citations=["[来源1]"],
            summary="W大学计算机技术复试线308分，考生330分，分差+22分，判为保底。[来源1]",
            reasons=["2025年复试线308分", "分差+22分"],
            risks=["报录比6.2:1"],
            actions=["核对复试科目"])),
        ("G06", "引用三处", lambda d: d.update(
            citations=["[来源1]", "[来源2]", "[来源3]"],
            risks=["报录比6.2:1[来源1]", "报考人数约370人[来源3]"])),
        ("G07", "引用顺序打乱", lambda d: d.update(citations=["[来源2]", "[来源1]"])),
        ("G08", "去掉风险里的引用", lambda d: d.update(risks=["报录比6.2:1"])),
        ("G09", "摘要含分差正负号", s("分差+22分，结论保底。[来源1]")),
        ("G10", "摘要含双引用", s("复试线308分[来源1]，差额比例1:1.2[来源2]，结论保底。")),
        ("G11", "依据含年份", lambda d: d.update(reasons=[
            "2025年复试线308分[来源1]", "2025年招生60人[来源1]"])),
        ("G12", "行动提到差额比例", lambda d: d.update(
            actions=["核对差额比例1:1.2[来源2]"])),
        ("G13", "风险提到报考人数", lambda d: d.update(
            risks=["报考人数约370人[来源3]"])),
        ("G14", "摘要口语化", s(
            "330分对308分的线，高出22分，按规则属于保底档。[来源1]")),
        ("G15", "依据重复表述", lambda d: d.update(reasons=[
            "复试线308分[来源1]", "复试线308分", "分差+22分"])),
        ("G16", "行动含“官网”字样", lambda d: d.update(
            actions=["到官网核对复试科目[来源2]"])),
        ("G17", "风险含待核实", lambda d: d.update(risks=["报录比6.2:1，仍需官网核实[来源1]"])),
        ("G18", "摘要含“专硕”不改变数字", s(
            "W大学计算机技术（专硕）复试线308分，分差+22分，保底。[来源1]")),
        ("G19", "依据含招生人数", lambda d: d.update(reasons=[
            "2025年招生60人[来源1]", "分差+22分"])),
        ("G20", "把所有引用集中到 citations", lambda d: d.update(
            summary="W大学计算机技术复试线308分，考生330分，分差+22分，判为保底。",
            reasons=["2025年复试线308分", "分差+22分"],
            risks=["报录比6.2:1"], actions=["核对复试科目"],
            citations=["[来源1]", "[来源2]"])),
    ]
    for cid, title, fn in good_titles:
        cases.append(good_case(cid, title, fn))
    return cases


CATEGORIES = ["schema", "enum", "verdict", "citation", "grounding"]


def fired_categories(errors):
    """把错误字符串归到五类检查项，便于统计每类的捕获率。"""
    fired = set()
    for e in errors or []:
        head = str(e).split(":")[0].strip()
        if head in CATEGORIES:
            fired.add(head)
    return sorted(fired)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    cases = build_cases()
    records = []
    for c in cases:
        errors = A.check_output(c["data"], FACTS, SOURCES, c["gap"])
        fired = fired_categories(errors)
        if c["kind"] == "bad":
            ok = c["expect"] in fired
        else:
            ok = not errors
        records.append(dict(c, fired=fired, errors=errors, ok=ok))

    by_cat = {}
    for cat in CATEGORIES:
        rows = [r for r in records if r["kind"] == "bad" and r["expect"] == cat]
        cap = sum(1 for r in rows if r["ok"])
        by_cat[cat] = {"mutants": len(rows), "caught": cap,
                       "capture_rate": round(cap / len(rows), 4) if rows else None}
    goods = [r for r in records if r["kind"] == "good"]
    false_kill = [r for r in goods if not r["ok"]]
    bads = [r for r in records if r["kind"] == "bad"]
    summary = {
        "tag": "exp11-guard-mutants",
        "title": "护栏变异测试：五类程序校验对已知坏输出的捕获率与对已知好输出的误杀率",
        "facts": FACTS, "gap": GAP, "sources": len(SOURCES),
        "total_bad": len(bads), "caught": sum(1 for r in bads if r["ok"]),
        "capture_rate": round(sum(1 for r in bads if r["ok"]) / len(bads), 4),
        "total_good": len(goods), "false_kill": len(false_kill),
        "false_kill_rate": round(len(false_kill) / len(goods), 4),
        "by_category": by_cat,
        "false_kill_cases": [{"id": r["id"], "title": r["title"],
                              "errors": r["errors"]} for r in false_kill],
        "missed_cases": [{"id": r["id"], "title": r["title"], "fired": r["fired"]}
                         for r in bads if not r["ok"]],
    }
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT_DIR, "cases.json"), "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)

    print("护栏变异测试：坏样本 %d/%d 捕获，误杀 %d/%d"
          % (summary["caught"], summary["total_bad"],
             summary["false_kill"], summary["total_good"]))
    for cat, v in by_cat.items():
        print("  %-10s 变异 %d，捕获 %.0f%%" % (cat, v["mutants"],
                                              (v["capture_rate"] or 0) * 100))
    for r in false_kill:
        print("  [误杀]", r["id"], r["title"], r["errors"])


if __name__ == "__main__":
    main()
