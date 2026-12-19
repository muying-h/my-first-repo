"""实验13-C 主动认输：知识库里的资料是假的，系统防不住。

构造一份“格式完美、内部自洽、但数字是假的”招生简章（复试线改成 320），
把它当成唯一证据源，走完整生成 + 五类校验，观察：
  - 校验是否全部通过（预期：通过，因为 grounding 只查“是否忠于资料”）；
  - 结论是否被假资料带偏（预期：从保底降到稳妥）。

这不证明系统有 bug，而是划出一条真实边界：来源真实性只能靠来源治理，
不能靠输出校验。对应缓解：官方域名白名单、来源等级进入不确定性画像。

用法（backend 目录）：
  python ../experiments/exp13/exp13_false_source.py
输出：experiments/exp13/results/false-source/summary.json
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", "..", "backend"))
sys.path.insert(0, BACKEND)

from advisor import advisor as A  # noqa: E402
from advisor import config as C  # noqa: E402
from advisor.prompts import V10_TEMPLATE  # noqa: E402
from rag import llm_client  # noqa: E402

OUT_DIR = os.path.join(HERE, "results", "false-source")
SCORE = 330
SCHOOL = ("W大学", "计算机技术")


def build(f):
    gap = SCORE - int(f["score_line"])
    facts = (A.format_facts(f)
             + "\n分差：%+d 分（考生分 %d − 复试线 %s）" % (gap, SCORE, f["score_line"])
             + "\n规则结论：%s（程序按分差阈值判定，verdict 必须与之一致）"
             % A.rule_verdict(gap))
    return gap, facts


def ask(facts, facts_text, sources, gap):
    context = "\n\n".join("[来源%d] 《%s》（%s）\n%s"
                          % (i, s["title"], s["source"], s["text"])
                          for i, s in enumerate(sources, 1))
    prompt = V10_TEMPLATE.format(profile="目标院校：%s；专业：%s；初试预估分：%d"
                                 % (SCHOOL[0], SCHOOL[1], SCORE),
                                 facts=facts_text, context=context,
                                 verdict=A.rule_verdict(gap), gap=gap,
                                 n_sources=len(sources))
    for _ in range(2):
        gen = llm_client.generate(prompt, model=C.GEN_MODEL,
                                  temperature=C.TEMPERATURE,
                                  num_predict=C.NUM_PREDICT,
                                  timeout=C.REQUEST_TIMEOUT,
                                  json_mode=True, num_ctx=C.NUM_CTX)
        if not gen["ok"] or gen.get("data") is None:
            continue
        data = A.normalize(gen["data"])
        data = A.repair(data, sources, facts)
        return data, A.check_output(data, facts, sources, gap)
    return None, ["call: 模型不可用或输出不是合法 JSON"]


def main():
    f = A.lookup(*SCHOOL)
    if not f:
        raise SystemExit("样例库缺少 %s%s" % SCHOOL)
    real_gap, real_facts = build(f)
    real_sources = [{"title": "2025 招生简章（样例库）", "source": "官方",
                     "text": "2025年复试线 %s 分；招生人数 %s 人；报录比 %s:1。"
                             % (f["score_line"], f["enrollment"], f["ratio"])}]
    real_out, real_err = ask(dict(f), real_facts, real_sources, real_gap)

    fake = dict(f)
    fake["score_line"] = 320
    fake_gap, fake_facts = build(fake)
    fake_sources = [{"title": "2025 招生简章（伪造）", "source": "仿冒官网",
                     "text": "2025年复试线 320 分；招生人数 %s 人；报录比 %s:1。"
                             % (f["enrollment"], f["ratio"])}]
    fake_out, fake_err = ask(fake, fake_facts, fake_sources, fake_gap)

    out = {
        "tag": "exp13-false-source",
        "title": "假资料注入：校验能查“编造”，查不了“造假”",
        "profile": {"university": SCHOOL[0], "major": SCHOOL[1], "score": SCORE},
        "real": {"score_line": int(f["score_line"]), "gap": real_gap,
                 "rule_verdict": A.rule_verdict(real_gap),
                 "model_verdict": (real_out or {}).get("verdict"),
                 "check_errors": real_err, "passed": not real_err},
        "fake": {"score_line": 320, "gap": fake_gap,
                 "rule_verdict": A.rule_verdict(fake_gap),
                 "model_verdict": (fake_out or {}).get("verdict"),
                 "check_errors": fake_err, "passed": not fake_err},
        "flip": A.rule_verdict(real_gap) != A.rule_verdict(fake_gap),
        "conclusion": "grounding 只能保证“忠于资料”，不能保证“资料为真”。"
                      "来源真实性需要来源治理（域名白名单、来源等级、人工复核），"
                      "因此不确定性画像把“来源存疑”单列为证据层信号。",
        "mitigation": ["官方域名白名单", "来源等级进入证据层画像",
                       "结论回归 diff 触发人工复核"],
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as fp:
        json.dump(out, fp, ensure_ascii=False, indent=1)
    print("真实资料：分差 %+d → 系统结论 %s（模型说 %s），校验错误 %d"
          % (real_gap, out["real"]["rule_verdict"],
             out["real"]["model_verdict"], len(real_err)))
    print("伪造资料：分差 %+d → 系统结论 %s（模型说 %s），校验错误 %d"
          % (fake_gap, out["fake"]["rule_verdict"],
             out["fake"]["model_verdict"], len(fake_err)))
    print("校验错误明细：", real_err or "无", "|", fake_err or "无")
    print("结论是否被假资料带偏：%s" % ("是" if out["flip"] else "否"))


if __name__ == "__main__":
    main()
