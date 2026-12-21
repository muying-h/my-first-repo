<template>
  <section class="planning">
    <header class="head">
      <div>
        <p class="eyebrow">择校情报 · 先自查硬条件，再谈推荐</p>
        <h1>报名前先算清：资格、名额、成本、同分去向与简章变更</h1>
        <p class="sub">全部为本地演示数据，来源等级显式标注；不承诺录取，也不参与 AI 评估判定。</p>
      </div>
    </header>

    <div class="picker card">
      <label>院校与专业
        <select v-model="selected" @change="reload">
          <option v-for="p in programs" :key="p.university + p.major + p.year"
            :value="p.university + '|' + p.major + '|' + p.year">
            {{ p.university }} · {{ p.major }}（{{ p.year }} 级，来源：{{ p.source_level }}）
          </option>
        </select>
      </label>
      <p v-if="cur" class="src">
        来源：{{ cur.source_level }}<span v-if="cur.fetched_at"> · 抓取日期 {{ cur.fetched_at }}</span>
        <span v-if="cur.source_note"> · {{ cur.source_note }}</span>
      </p>
    </div>

    <div class="grid2">
      <form class="card" @submit.prevent="runEligibility">
        <h2>① 报考资格体检器</h2>
        <p class="hint">检查同等学力加试、毕业年限、四六级门槛、跨考限制。</p>
        <div class="grid2 inner">
          <label>学历类型
            <select v-model="form.education">
              <option v-for="e in educations" :key="e" :value="e">{{ e }}</option>
            </select>
          </label>
          <label>毕业年份
            <input v-model.number="form.graduation_year" type="number" min="1980" max="2100" />
          </label>
        </div>
        <div class="checks-row">
          <label class="cb"><input v-model="form.cet4" type="checkbox" /> 已过四级</label>
          <label class="cb"><input v-model="form.cet6" type="checkbox" /> 已过六级</label>
          <label class="cb"><input v-model="form.cross_major" type="checkbox" /> 跨专业报考</label>
        </div>
        <button class="primary" :disabled="checking">{{ checking ? '检查中…' : '开始体检' }}</button>
        <p v-if="eligError" class="tip bad">{{ eligError }}</p>
        <div v-if="elig">
          <p class="verdict" :class="{ bad: !elig.summary.eligible }">
            {{ elig.summary.eligible ? '硬条件自查通过' : '存在硬条件不满足' }}
            <span class="muted">（通过 {{ elig.summary.pass }} · 提醒 {{ elig.summary.warn }} · 不通过 {{ elig.summary.fail }}）</span>
          </p>
          <ul class="checks">
            <li v-for="c in elig.checks" :key="c.key">
              <span class="tag" :class="c.status">{{ statusLabel(c.status) }}</span>
              <span class="ck-label">{{ c.label }}</span>
              <span class="ck-detail">{{ c.detail }}</span>
            </li>
          </ul>
          <p class="disclaimer">{{ elig.disclaimer }}</p>
        </div>
      </form>

      <div class="col">
        <div class="card">
          <h2>② 统考名额计算器</h2>
          <p v-if="quota" class="formula">{{ quota.formula }}</p>
          <div v-if="quota" class="calc">
            <div><span>总计划</span><b>{{ quota.enrollment_total }}</b></div>
            <div><span>− 推免</span><b>{{ quota.recommended_exempt }}</b></div>
            <div><span>− 专项计划</span><b>{{ quota.special_plan }}</b></div>
            <div class="total"><span>= 真实统考名额</span><b>{{ quota.actual_quota }}</b></div>
          </div>
          <p class="hint">看起来招 40 人，不等于统考招 40 人。</p>
        </div>

        <div class="card">
          <h2>③ 读研成本计算器</h2>
          <p v-if="cost" class="formula">{{ cost.formula }}</p>
          <div v-if="cost" class="calc">
            <div><span>学费（{{ cost.years }} 年）</span><b>¥{{ cost.tuition_total }}</b></div>
            <div><span>− 奖助（{{ cost.years }} 年）</span><b>¥{{ cost.scholarship_total }}</b></div>
            <div><span>+ 住宿（{{ cost.dorm_available ? '提供宿舍' : '不提供宿舍' }}）</span><b>¥{{ cost.dorm_total }}</b></div>
            <div class="total"><span>= 三年净成本</span><b>¥{{ cost.net_cost }}</b></div>
          </div>
          <p v-if="cost && cost.note" class="tip bad">{{ cost.note }}</p>
        </div>
      </div>
    </div>

    <div class="grid2">
      <div class="card">
        <h2>④ 同分去向图</h2>
        <p class="hint">输入初试分数，看同分段考生最后去了哪（分数段 ±{{ band }} 分）。</p>
        <div class="score-row">
          <input v-model.number="score" type="number" min="0" max="500" placeholder="如 330" />
          <button class="primary" :disabled="loadingOutcome" @click="loadOutcomes">
            {{ loadingOutcome ? '查询中…' : '查看同分去向' }}
          </button>
        </div>
        <p v-if="outcomeError" class="tip bad">{{ outcomeError }}</p>
        <div v-if="outcome">
          <p class="hint">
            {{ outcome.university }} {{ outcome.major }} · {{ outcome.score }} 分 ·
            区间 {{ outcome.range[0] }}–{{ outcome.range[1] }} · 样本 {{ outcome.total }} 条
            <span class="tag demo">{{ outcome.source_level }}</span>
          </p>
          <div v-if="outcome.total" class="bars">
            <div v-for="d in outcome.distribution" :key="d.outcome" class="bar-row">
              <span class="bar-label">{{ d.label }}</span>
              <div class="bar-track">
                <div class="bar-fill" :class="'o-' + d.outcome" :style="{ width: d.pct + '%' }"></div>
              </div>
              <span class="bar-val">{{ d.count }} 人 · {{ d.pct }}%</span>
            </div>
          </div>
          <p v-else class="hint">{{ outcome.message }}</p>
        </div>
      </div>

      <div class="card">
        <h2>⑤ 简章变更 · 人话解释</h2>
        <p class="hint">缩招、改科目、涨学费、不提供宿舍、专业撤销预警。</p>
        <ul class="changes">
          <li v-for="c in changes" :key="c.id">
            <div class="ch-head">
              <span class="tag kind">{{ c.kind_label }}</span>
              <b>{{ c.title }}</b>
            </div>
            <p class="ch-text">{{ c.plain_text }}</p>
            <p class="ch-meta">
              {{ c.university }} {{ c.major }} · 生效 {{ c.effective_year }} ·
              来源 {{ c.source_level }} · 发布 {{ c.published_at || '—' }}
            </p>
          </li>
        </ul>
        <p v-if="!changes.length" class="hint">暂无变更记录。</p>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import {
  checkEligibility, fetchChanges, fetchCost, fetchOutcomes, fetchPrograms, fetchQuota,
} from '../planning'
import { errMsg } from '../api'

const educations = ['本科应届', '本科往届', '同等学力', '专科']
const programs = ref([])
const selected = ref('')
const cur = ref(null)
const quota = ref(null)
const cost = ref(null)
const changes = ref([])
const outcome = ref(null)
const score = ref(330)
const band = 5
const outcomeError = ref('')
const loadingOutcome = ref(false)
const elig = ref(null)
const eligError = ref('')
const checking = ref(false)
const form = reactive({
  education: '本科往届', graduation_year: 2024, cet4: false, cet6: false, cross_major: false,
})

const params = computed(() => {
  if (!cur.value) return null
  return { university: cur.value.university, major: cur.value.major, year: cur.value.year }
})

function statusLabel(s) {
  return { pass: '通过', warn: '提醒', fail: '不通过' }[s] || s
}

async function reload() {
  const p = programs.value.find((x) => `${x.university}|${x.major}|${x.year}` === selected.value)
  cur.value = p || null
  if (!p) return
  elig.value = null
  eligError.value = ''
  outcome.value = null
  outcomeError.value = ''
  const q = { university: p.university, major: p.major, year: p.year }
  try {
    const [qu, co, ch] = await Promise.all([
      fetchQuota(q), fetchCost(q), fetchChanges({ university: p.university, major: p.major }),
    ])
    quota.value = qu
    cost.value = co
    changes.value = ch.results || []
  } catch (e) {
    eligError.value = errMsg(e, '加载择校情报失败')
  }
}

async function runEligibility() {
  if (!params.value) return
  checking.value = true
  eligError.value = ''
  try {
    elig.value = await checkEligibility({ ...params.value, ...form })
  } catch (e) {
    eligError.value = errMsg(e, '体检失败')
  } finally {
    checking.value = false
  }
}

async function loadOutcomes() {
  if (!params.value) return
  outcomeError.value = ''
  if (score.value === '' || score.value === null || Number.isNaN(Number(score.value))) {
    outcomeError.value = '请输入有效的初试分数'
    return
  }
  loadingOutcome.value = true
  try {
    outcome.value = await fetchOutcomes({ ...params.value, score: score.value, band })
  } catch (e) {
    outcomeError.value = errMsg(e, '查询同分去向失败')
  } finally {
    loadingOutcome.value = false
  }
}

onMounted(async () => {
  try {
    const r = await fetchPrograms()
    programs.value = r.results || []
    if (programs.value.length) {
      const p = programs.value[0]
      selected.value = `${p.university}|${p.major}|${p.year}`
      await reload()
    }
  } catch (e) {
    eligError.value = errMsg(e, '加载失败，请确认后端已启动')
  }
})
</script>

<style scoped>
.planning { max-width: 1080px; margin: 0 auto; padding: 32px 20px 60px; }
.head { margin-bottom: 16px; }
.eyebrow { color: #b4451f; font-size: 12px; letter-spacing: 2px; margin: 0 0 6px; }
h1 { margin: 0 0 6px; font-size: 25px; color: #0f172a; }
.sub { color: #55606b; margin: 0; font-size: 13px; }
.card { background: #fff; border: 1px solid #e3e8e6; border-radius: 6px; padding: 18px; }
.picker { margin-bottom: 16px; }
.picker select { width: 100%; margin-top: 6px; border: 1px solid #d8ded9; border-radius: 6px;
  padding: 9px 10px; font: inherit; }
label { display: block; font-size: 12px; color: #55606b; }
.src { font-size: 11px; color: #8a938d; margin: 8px 0 0; }
.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }
.inner { margin-bottom: 10px; }
.col { display: grid; gap: 16px; align-content: start; }
h2 { margin: 0 0 6px; font-size: 16px; color: #0f3d3e; }
.hint { font-size: 12px; color: #8a938d; margin: 0 0 10px; line-height: 1.6; }
input, select { width: 100%; box-sizing: border-box; margin-top: 6px;
  border: 1px solid #d8ded9; border-radius: 6px; padding: 8px 10px; font: inherit; }
.checks-row { display: flex; gap: 14px; flex-wrap: wrap; margin: 10px 0; }
.cb { display: flex; align-items: center; gap: 6px; font-size: 13px; color: #3a4650; }
.cb input { width: auto; margin: 0; }
.primary { background: #0f3d3e; color: #fff; border: 0; border-radius: 6px;
  padding: 9px 18px; cursor: pointer; }
.primary:disabled { opacity: .6; cursor: default; }
.tip.bad { color: #b4451f; font-size: 12px; }
.verdict { margin: 12px 0 6px; font-weight: 600; color: #1f6d4a; font-size: 14px; }
.verdict.bad { color: #b4451f; }
.muted { font-weight: 400; color: #8a938d; font-size: 12px; }
.checks { list-style: none; padding: 0; margin: 8px 0 0; }
.checks li { display: grid; grid-template-columns: 52px 70px 1fr; gap: 8px;
  padding: 7px 0; border-top: 1px solid #eef2ef; font-size: 13px; align-items: start; }
.tag { display: inline-block; font-size: 11px; padding: 1px 7px; border-radius: 4px;
  background: #eef2ef; color: #55606b; text-align: center; white-space: nowrap; }
.tag.pass { background: #e6f4ec; color: #1f6d4a; }
.tag.warn { background: #fdf3e2; color: #9a6208; }
.tag.fail { background: #fbe9e4; color: #b4451f; }
.tag.demo { background: #eef2f8; color: #4b5b73; margin-left: 6px; }
.tag.kind { background: #fbf1ec; color: #b4451f; margin-right: 6px; }
.ck-label { font-weight: 600; color: #0f172a; }
.ck-detail { color: #3a4650; line-height: 1.6; }
.disclaimer { font-size: 11px; color: #8a938d; margin: 10px 0 0; line-height: 1.6; }
.formula { font-size: 11px; color: #8a938d; margin: 0 0 8px; }
.calc div { display: flex; justify-content: space-between; padding: 6px 0;
  border-top: 1px solid #eef2ef; font-size: 13px; color: #3a4650; }
.calc div.total { border-top: 2px solid #0f3d3e; color: #0f3d3e; font-weight: 600; }
.score-row { display: flex; gap: 8px; align-items: center; }
.score-row input { max-width: 140px; margin: 0; }
.bars { margin-top: 8px; }
.bar-row { display: grid; grid-template-columns: 44px 1fr 110px; gap: 8px;
  align-items: center; margin-bottom: 8px; font-size: 12px; }
.bar-label { color: #3a4650; }
.bar-track { background: #f1f5f3; border-radius: 4px; height: 16px; overflow: hidden; }
.bar-fill { height: 100%; background: #0f3d3e; }
.bar-fill.o-上岸 { background: #1f6d4a; }
.bar-fill.o-调剂 { background: #b45309; }
.bar-fill.o-二战 { background: #6b7280; }
.bar-val { color: #55606b; text-align: right; font-variant-numeric: tabular-nums; }
.changes { list-style: none; padding: 0; margin: 0; }
.changes li { padding: 10px 0; border-top: 1px solid #eef2ef; }
.changes li:first-child { border-top: 0; padding-top: 0; }
.ch-head { display: flex; align-items: center; flex-wrap: wrap; font-size: 13px; color: #0f172a; }
.ch-text { margin: 5px 0 4px; font-size: 12px; color: #3a4650; line-height: 1.7; }
.ch-meta { margin: 0; font-size: 11px; color: #8a938d; }
@media (max-width: 820px) {
  .grid2 { grid-template-columns: 1fr; }
}
</style>
