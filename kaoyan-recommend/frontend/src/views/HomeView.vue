<template>
  <div>
    <section class="hero">
      <span class="tag tag-brand">考研择校辅助 · 课程实践</span>
      <h1>把考研择校，变成一件有依据的事</h1>
      <p>
        填写本科背景与初试预估分，先得到按规则初筛的院校清单，
        再对每一所目标院校发起 AI 报考把握评估：结论、依据、风险和下一步建议都可追溯、可修改。
      </p>
      <div class="hero-actions">
        <router-link class="btn btn-primary" to="/profile">开始评估</router-link>
        <router-link class="btn btn-ghost" to="/universities">浏览院校库</router-link>
      </div>
    </section>

    <section class="steps">
      <div class="step">
        <div class="num">1</div>
        <h3>录入背景</h3>
        <p>本科院校、专业、成绩排名、目标专业与意向地域，用于生成个人初筛清单。</p>
      </div>
      <div class="step">
        <div class="num">2</div>
        <h3>规则初筛</h3>
        <p>按院校层次、地域匹配和成绩排名打分排序，给出可解释的候选清单。</p>
      </div>
      <div class="step">
        <div class="num">3</div>
        <h3>AI 评估与记录</h3>
        <p>逐校评估把握，展示检索来源与程序校验；结果可编辑、转人工，并保存在“我的记录”。</p>
      </div>
    </section>

    <div class="notice notice-warn">
      <b>数据说明</b>
      当前院校库使用 Z / Y / W 三所脱敏示例院校与演示数据，不对应真实招生信息；
      AI 结论只依据样例知识库，重要决定请以院校研究生院官网为准。
    </div>

    <section class="metric-row">
      <div class="metric">
        <b>3 所</b>
        <span>示例院校（985 / 211 / 双非）</span>
      </div>
      <div class="metric">
        <b>3 年</b>
        <span>2023–2025 复试线记录</span>
      </div>
      <div class="metric">
        <b>全程留痕</b>
        <span>任务编号、状态与来源可查</span>
      </div>
    </section>
  </div>
</template>
