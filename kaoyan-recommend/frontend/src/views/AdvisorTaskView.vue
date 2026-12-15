<template>
  <div class="task-page">
    <div class="topbar">
      <button class="back" @click="goBack">← 返回院校库</button>
      <button class="ghost" @click="load(false)">刷新状态</button>
    </div>

    <div v-if="loading && !task" class="panel">正在读取任务状态…</div>
    <div v-else-if="fatal && !task" class="alert error">
      <b>任务状态读取失败</b>
      <p>{{ fatal }}</p>
      <button class="ghost" @click="load(false)">重试读取</button>
    </div>

    <template v-else-if="task">
      <div class="head">
        <div>
          <h2>报考把握评估</h2>
          <p class="no">
            任务编号 {{ task.task_no }}
            <span v-if="task.parent_task_no"> · 由 {{ task.parent_task_no }} 重试生成</span>
          </p>
          <p class="target">
            {{ task.input.target_university }} · {{ task.input.target_major }}
            <span v-if="task.input.region"> · 意向 {{ task.input.region }}</span>
          </p>
        </div>
        <span class="pill" :class="task.status">{{ task.status_text }}</span>
      </div>

      <div class="meta">
        <div><span>初试预估分</span><b>{{ task.input.score }} 分</b></div>
        <div><span>本科背景</span><b>{{ task.input.background || '未填写' }}</b></div>
        <div><span>模型</span><b>{{ task.model || '规则引擎 / 待调用' }}</b></div>
        <div><span>调用次数</span><b>{{ task.attempts }}</b></div>
        <div><span>已等待 / 耗时</span><b>{{ task.elapsed_seconds }} 秒</b></div>
        <div><span>创建时间</span><b>{{ formatTime(task.created_at) }}</b></div>
      </div>

      <div v-if="pollError" class="alert warn">
        <b>状态刷新中断</b>
        <p>{{ pollError }} 任务仍在服务端执行，可点击右上角“刷新状态”继续查询。</p>
      </div>

      <!-- 等待 / 处理中 -->
      <div v-if="isRunning" class="panel running">
        <div class="spinner"></div>
        <div class="running-text">
          <h3>{{ task.status === 'waiting' ? '任务已提交，等待处理' : 'AI 正在生成结论' }}</h3>
          <p>已等待 {{ task.elapsed_seconds }} 秒。模型无法提供真实进度，页面只显示已等待时间，不显示虚假百分比。</p>
          <p class="hint">可以离开或刷新页面，任务编号会保留状态；请勿重复提交同一评估。</p>
        </div>
        <button class="danger" @click="cancel">取消本次评估</button>
      </div>

      <!-- 已取消 -->
      <div v-if="task.status === 'cancelled'" class="alert info">
        <b>本次评估已取消</b>
        <p>取消会立即停止页面等待。正在执行的模型调用无法强行中断；若它稍后返回，结果会被丢弃，不写入任务。</p>
        <p v-if="task.late_discarded" class="hint">已确认：迟到的模型结果已丢弃，任务中没有混入新结果。</p>
        <p v-else class="hint">若模型仍在运行，请稍后刷新状态查看是否已丢弃迟到结果。</p>
      </div>
      <div v-if="task.status === 'cancelled'" class="actions">
        <button class="primary" @click="retry">重新发起评估</button>
        <button class="ghost" @click="goBack">返回院校库</button>
      </div>

      <!-- 失败 -->
      <template v-if="task.status === 'failed'">
        <div class="alert error">
          <b>{{ task.error.code }}：{{ task.error.message }}</b>
          <p>当前状态：任务失败，本次没有得到完整的 AI 结论。你可以重试，或转人工处理。</p>
        </div>
        <div v-if="result" class="degraded">
          <div class="degraded-head">规则引擎降级结果（未经过模型解释）</div>
          <div v-if="result.verdict" class="verdict-row">
            <span class="verdict-badge" :class="verdictClass(result.verdict)">{{ result.verdict }}</span>
            <span v-if="result.gap !== null && result.gap !== undefined" class="gap">分差 {{ signed(result.gap) }} 分</span>
          </div>
          <p class="summary">{{ result.summary }}</p>
          <p v-for="(r, i) in result.risks || []" :key="'fr' + i" class="risk-line">风险：{{ r }}</p>
          <p class="hint">该结果来自规则阈值判断，不含检索引用，请以官网数据为准。</p>
        </div>
        <div class="actions">
          <button class="primary" @click="retry">重试</button>
          <button class="ghost" @click="handoffOpen = !handoffOpen">转人工处理</button>
          <button class="ghost" @click="goBack">返回院校库</button>
        </div>
      </template>

      <!-- 成功 -->
      <template v-if="task.status === 'success' && result">
        <div v-if="task.degraded" class="alert warn">
          <b>已降级为规则结论</b>
          <p>模型输出未通过程序校验（字段、结论、引用或数值核对），系统没有展示未经验证的模型内容，已回退到规则结论。</p>
          <p v-if="result.errors && result.errors.length" class="hint">最后一次校验问题：{{ result.errors.join('；') }}</p>
        </div>

        <div v-if="task.abandoned" class="alert info">
          <b>你已放弃本次结果</b>
          <p>记录仍保留用于审计，不会用于推荐。可以重新生成，或返回院校库重新选择。</p>
        </div>

        <div v-if="isRefusal" class="alert warn">
          <b>无法给出有依据的结论</b>
          <p>{{ result.summary }}</p>
          <p class="hint">AI 没有调用模型编造答案。请更换院校/专业，或转人工咨询。</p>
        </div>

        <template v-else>
          <div class="verdict-card" :class="verdictClass(display.verdict)">
            <div class="verdict-row">
              <span class="verdict-label">AI 结论</span>
              <span class="verdict-big">{{ display.verdict }}</span>
              <span v-if="display.gap !== null && display.gap !== undefined" class="gap">
                分差 {{ signed(display.gap) }} 分
              </span>
              <span v-if="edited" class="edited-tag">人工修改稿</span>
            </div>
            <p class="summary">{{ display.summary }}</p>
          </div>

          <div class="columns">
            <div class="col">
              <h3>依据</h3>
              <ul><li v-for="(r, i) in display.reasons || []" :key="'r' + i">{{ r }}</li></ul>
              <p v-if="!(display.reasons || []).length" class="hint">无</p>
            </div>
            <div class="col">
              <h3>风险</h3>
              <ul><li v-for="(r, i) in display.risks || []" :key="'k' + i">{{ r }}</li></ul>
              <p v-if="!(display.risks || []).length" class="hint">无</p>
            </div>
            <div class="col">
              <h3>下一步建议</h3>
              <ul><li v-for="(r, i) in display.actions || []" :key="'a' + i">{{ r }}</li></ul>
              <p v-if="!(display.actions || []).length" class="hint">无</p>
            </div>
          </div>

          <div v-if="sources.length" class="sources">
            <h3>参考资料（{{ sources.length }} 段）</h3>
            <ol>
              <li v-for="s in sources" :key="s.chunk_id">
                <b>{{ s.no }} {{ s.title }}</b>
                <span class="src">{{ s.source }}</span>
              </li>
            </ol>
            <p class="hint">正文中的 [来源n] 与上表编号对应；来源只展示定位，不展示全文，请到原始资料核对。</p>
          </div>
          <p v-else class="hint">本次没有可展示的检索来源，结论主要依据样例库数据。</p>

          <div class="checks">
            <span>程序校验：{{ result.checks || '—' }}</span>
            <span>模型调用：{{ task.attempts }} 次</span>
            <span v-if="result.gap !== undefined">规则分差：{{ signed(result.gap) }} 分</span>
            <span v-if="task.saved_at">人工保存：{{ formatTime(task.saved_at) }}</span>
          </div>

          <div v-if="editOpen" class="editor">
            <h3>编辑并保存</h3>
            <label>结论摘要<textarea v-model="editForm.summary" rows="3" /></label>
            <label>依据（每行一条）<textarea v-model="editForm.reasons" rows="3" /></label>
            <label>风险（每行一条）<textarea v-model="editForm.risks" rows="3" /></label>
            <label>建议（每行一条）<textarea v-model="editForm.actions" rows="3" /></label>
            <div class="editor-actions">
              <button class="primary small" :disabled="saving" @click="saveEdit">{{ saving ? '保存中…' : '保存修改' }}</button>
              <button class="ghost" @click="editOpen = false">取消</button>
            </div>
          </div>

          <div v-if="confirmSave" class="confirm-mask">
            <div class="confirm-box">
              <h3>确认保存修改稿</h3>
              <p class="confirm-line">对象：{{ task.task_no }}（{{ task.input && task.input.target_university }} {{ task.input && task.input.target_major }} {{ task.input && task.input.score }} 分）</p>
              <p class="confirm-line">写入：摘要 1 条、依据 {{ lines(editForm.reasons).length }} 条、风险 {{ lines(editForm.risks).length }} 条、建议 {{ lines(editForm.actions).length }} 条。</p>
              <p class="hint">影响：覆盖已有 edited_json（如有），不修改 AI 原始结果 result_json；取消后原记录保持不变。</p>
              <div class="confirm-actions">
                <button class="ghost" @click="confirmSave = false">取消</button>
                <button class="primary small" :disabled="saving" @click="doSave">确认保存</button>
              </div>
            </div>
          </div>

          <div class="actions">
            <button class="primary" @click="retry">重新生成</button>
            <button class="ghost" @click="openEdit">编辑并保存</button>
            <button class="ghost" @click="handoffOpen = !handoffOpen">转人工处理</button>
            <button class="danger-ghost" @click="abandon">放弃结果</button>
            <button class="ghost" @click="goBack">返回院校库</button>
          </div>
        </template>

        <div v-if="isRefusal" class="actions">
          <button class="ghost" @click="handoffOpen = !handoffOpen">转人工处理</button>
          <button class="ghost" @click="goBack">返回院校库</button>
        </div>
      </template>

      <div v-if="task.handoff" class="alert info">
        <b>已转人工处理</b>
        <p>时间：{{ formatTime(task.handoff_at) }}</p>
        <p v-if="task.handoff_note">备注：{{ task.handoff_note }}</p>
      </div>

      <div v-if="handoffOpen" class="editor">
        <h3>转人工处理</h3>
        <p class="hint">AI 结果不确定或涉及重要决定时，可交给人工核对。备注会随任务保存。</p>
        <textarea v-model="handoffNote" rows="3" maxlength="500" placeholder="例如：报录比缺失，请老师帮忙核对官网数据" />
        <div class="editor-actions">
          <button class="primary small" :disabled="handing" @click="doHandoff">{{ handing ? '提交中…' : '提交转人工' }}</button>
          <button class="ghost" @click="handoffOpen = false">取消</button>
        </div>
      </div>

      <div class="trust">
        <strong>请核验：</strong>AI 结论可能不准确或不完整，尤其是报录比、招生人数等数据；
        请以院校研究生院官网为准。涉及重大决定时建议转人工或咨询老师。
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http, { errMsg } from '../api'

const route = useRoute()
const router = useRouter()
const taskNo = route.params.taskNo

const task = ref(null)
const loading = ref(true)
const fatal = ref('')
const pollError = ref('')
const editOpen = ref(false)
const confirmSave = ref(false)
const handoffOpen = ref(false)
const handoffNote = ref('')
const saving = ref(false)
const handing = ref(false)
const editForm = reactive({ summary: '', reasons: '', risks: '', actions: '' })

let timer = null
let pollFails = 0
let alive = true

const result = computed(() => task.value && task.value.result)
const edited = computed(() => task.value && task.value.edited)
const isRunning = computed(() => task.value && ['waiting', 'processing'].includes(task.value.status))
const isRefusal = computed(() => result.value && ['no_data', 'out_of_scope'].includes(result.value.status))
const sources = computed(() => (result.value && result.value.sources) || [])

const display = computed(() => {
  const base = result.value || {}
  const ed = edited.value
  if (!ed) return { ...base, reasons: base.reasons || [], risks: base.risks || [], actions: base.actions || [] }
  return {
    ...base,
    summary: ed.summary || base.summary,
    reasons: ed.reasons && ed.reasons.length ? ed.reasons : base.reasons,
    risks: ed.risks && ed.risks.length ? ed.risks : base.risks,
    actions: ed.actions && ed.actions.length ? ed.actions : base.actions,
  }
})

const verdictClass = (v) => ({
  保底: 'safe', 稳妥: 'match', 冲刺: 'risk', 不建议: 'no',
}[v] || 'unknown')

const signed = (n) => (n > 0 ? '+' : '') + n

const formatTime = (s) => {
  if (!s) return '—'
  const d = new Date(s)
  if (Number.isNaN(d.getTime())) return s
  return d.toLocaleString('zh-CN', { hour12: false })
}

const goBack = () => router.push('/universities')

const schedule = () => {
  if (!alive || !task.value) return
  if (!['waiting', 'processing'].includes(task.value.status)) return
  clearTimeout(timer)
  timer = setTimeout(() => load(true), 1500)
}

const load = async (silent = false) => {
  if (!alive) return
  try {
    const { data } = await http.get(`/advisor/tasks/${taskNo}`)
    task.value = data
    pollFails = 0
    pollError.value = ''
    fatal.value = ''
    loading.value = false
    schedule()
  } catch (e) {
    loading.value = false
    pollFails += 1
    if (!silent) fatal.value = '无法连接后端或任务不存在，请检查服务是否启动。'
    if (pollFails >= 2) {
      pollError.value = '连续多次未能读取任务状态，已停止自动刷新。'
      return
    }
    clearTimeout(timer)
    timer = setTimeout(() => load(true), 3000)
  }
}

const cancel = async () => {
  if (!window.confirm('取消后本次评估不会保存结果，确定取消吗？')) return
  try {
    const { data } = await http.post(`/advisor/tasks/${taskNo}/cancel`)
    task.value = data
    // 稍后再读一次，确认迟到的模型结果是否已丢弃
    setTimeout(() => load(true), 3000)
  } catch (e) {
    alert(errMsg(e, '取消失败，请稍后重试'))
  }
}

const retry = async () => {
  try {
    const { data } = await http.post(`/advisor/tasks/${taskNo}/retry`)
    router.push('/advisor/task/' + data.task_no)
  } catch (e) {
    alert(errMsg(e, '重试失败，请稍后重试'))
  }
}

const openEdit = () => {
  editForm.summary = display.value.summary || ''
  editForm.reasons = (display.value.reasons || []).join('\n')
  editForm.risks = (display.value.risks || []).join('\n')
  editForm.actions = (display.value.actions || []).join('\n')
  editOpen.value = true
}

const lines = (s) => s.split('\n').map((x) => x.trim()).filter(Boolean).slice(0, 8)

const saveEdit = () => {
  confirmSave.value = true
}

const doSave = async () => {
  saving.value = true
  try {
    const { data } = await http.post(`/advisor/tasks/${taskNo}/save`, {
      summary: editForm.summary,
      reasons: lines(editForm.reasons),
      risks: lines(editForm.risks),
      actions: lines(editForm.actions),
      confirmed: true,
    })
    task.value = data
    confirmSave.value = false
    editOpen.value = false
  } catch (e) {
    alert(errMsg(e, '保存失败，请稍后重试'))
  } finally {
    saving.value = false
  }
}

const doHandoff = async () => {
  handing.value = true
  try {
    const { data } = await http.post(`/advisor/tasks/${taskNo}/handoff`, { note: handoffNote.value })
    task.value = data
    handoffOpen.value = false
  } catch (e) {
    alert(errMsg(e, '转人工失败，请稍后重试'))
  } finally {
    handing.value = false
  }
}

const abandon = async () => {
  if (!window.confirm('放弃后本次结果不会用于任何判断，记录仅保留审计。确定放弃吗？')) return
  try {
    const { data } = await http.post(`/advisor/tasks/${taskNo}/abandon`)
    task.value = data
  } catch (e) {
    alert(errMsg(e, '操作失败，请稍后重试'))
  }
}

load(false)

onUnmounted(() => {
  alive = false
  clearTimeout(timer)
})
</script>

<style scoped>
.task-page { max-width: 900px; margin: 28px auto 70px; padding: 0 16px; color: #1f2329; }
.topbar { display: flex; justify-content: space-between; margin-bottom: 10px; }
.back { border: none; background: none; color: #2563eb; cursor: pointer; font-size: 14px; padding: 0; }
.ghost { border: 1px solid #d1d5db; background: #fff; border-radius: 8px; padding: 7px 14px; cursor: pointer; font-size: 14px; }
.head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; }
h2 { margin: 0 0 4px; font-size: 26px; }
.no { margin: 0; color: #6b7280; font-size: 13px; }
.target { margin: 4px 0 0; font-weight: 600; }
.pill { border-radius: 999px; padding: 5px 14px; font-size: 13px; white-space: nowrap; }
.pill.waiting { background: #f3f4f6; color: #4b5563; }
.pill.processing { background: #eff6ff; color: #1d4ed8; }
.pill.success { background: #ecfdf5; color: #047857; }
.pill.failed { background: #fef2f2; color: #b91c1c; }
.pill.cancelled { background: #f9fafb; color: #6b7280; }
.meta { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 16px 0 18px; }
.meta div { background: #f9fafb; border: 1px solid #eef0f3; border-radius: 10px; padding: 9px 12px; overflow: hidden; }
.meta span { display: block; color: #6b7280; font-size: 12px; margin-bottom: 3px; }
.meta b { font-size: 14px; word-break: break-all; }
.panel { background: #fff; border: 1px solid #e5e7eb; border-radius: 14px; padding: 20px; margin-bottom: 16px; }
.running { display: flex; align-items: center; gap: 16px; }
.running-text { flex: 1; }
.running-text h3 { margin: 0 0 6px; }
.running-text p { margin: 4px 0; color: #4b5563; line-height: 1.65; font-size: 14px; }
.spinner { width: 30px; height: 30px; border-radius: 50%; border: 3px solid #dbeafe; border-top-color: #2563eb; animation: spin 0.9s linear infinite; flex: none; }
@keyframes spin { to { transform: rotate(360deg); } }
.danger { border: 1px solid #fecaca; background: #fff; color: #b91c1c; border-radius: 8px; padding: 8px 14px; cursor: pointer; white-space: nowrap; }
.danger-ghost { border: 1px solid #fecaca; background: #fff; color: #b91c1c; border-radius: 8px; padding: 8px 14px; cursor: pointer; }
.alert { border-radius: 10px; padding: 12px 14px; font-size: 14px; line-height: 1.7; margin-bottom: 14px; }
.alert.error { background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }
.alert.warn { background: #fffbeb; border: 1px solid #fde68a; color: #92400e; }
.alert.info { background: #eff6ff; border: 1px solid #bfdbfe; color: #1e40af; }
.alert p { margin: 5px 0 0; }
.hint { color: #6b7280; font-size: 12px; line-height: 1.65; }
.degraded { background: #fffbeb; border: 1px solid #fde68a; border-radius: 14px; padding: 18px; margin-bottom: 16px; }
.degraded-head { font-weight: 700; color: #92400e; margin-bottom: 8px; }
.summary { line-height: 1.8; margin: 8px 0; }
.verdict-card { border-radius: 14px; padding: 20px 22px; margin-bottom: 16px; border: 1px solid #e5e7eb; background: #fff; }
.verdict-card.safe { background: #ecfdf5; border-color: #a7f3d0; }
.verdict-card.match { background: #eff6ff; border-color: #bfdbfe; }
.verdict-card.risk { background: #fff7ed; border-color: #fed7aa; }
.verdict-card.no { background: #fef2f2; border-color: #fecaca; }
.verdict-card.unknown { background: #f9fafb; }
.verdict-row { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }
.verdict-label { color: #6b7280; font-size: 13px; }
.verdict-big { font-size: 34px; font-weight: 800; letter-spacing: 2px; }
.verdict-badge { display: inline-block; padding: 4px 12px; border-radius: 999px; background: #fff; border: 1px solid #e5e7eb; font-weight: 700; }
.verdict-badge.safe { color: #047857; }
.verdict-badge.match { color: #1d4ed8; }
.verdict-badge.risk { color: #c2410c; }
.verdict-badge.no { color: #b91c1c; }
.gap { color: #4b5563; font-size: 14px; }
.edited-tag { background: #f3e8ff; color: #7e22ce; border-radius: 999px; padding: 3px 10px; font-size: 12px; }
.columns { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 18px; }
.col { background: #fff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 14px 16px; }
.col h3 { margin: 0 0 8px; font-size: 15px; }
.col ul { margin: 0; padding-left: 18px; line-height: 1.8; font-size: 14px; }
.sources { background: #fff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 14px 16px; margin-bottom: 14px; }
.sources h3 { margin: 0 0 8px; font-size: 15px; }
.sources ol { margin: 0; padding-left: 20px; }
.sources li { margin-bottom: 7px; line-height: 1.6; }
.sources b { display: block; font-size: 14px; }
.src { color: #6b7280; font-size: 12px; word-break: break-all; }
.checks { display: flex; flex-wrap: wrap; gap: 8px 18px; color: #6b7280; font-size: 12px; margin-bottom: 16px; }
.risk-line { color: #92400e; font-size: 14px; margin: 4px 0; }
.editor { background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 12px; padding: 16px; margin-bottom: 14px; }
.editor h3 { margin: 0 0 10px; font-size: 16px; }
.editor label { display: block; font-size: 13px; color: #4b5563; margin-bottom: 10px; }
.editor textarea { display: block; width: 100%; box-sizing: border-box; margin-top: 5px; border: 1px solid #d1d5db; border-radius: 8px; padding: 8px 10px; font-size: 14px; font-family: inherit; }
.editor-actions { display: flex; gap: 10px; }
.actions { display: flex; flex-wrap: wrap; gap: 10px; margin: 20px 0 8px; }
.primary { border: none; border-radius: 8px; background: #2563eb; color: #fff; padding: 9px 18px; cursor: pointer; font-size: 14px; }
.primary:disabled { background: #93c5fd; cursor: not-allowed; }
.primary.small { padding: 7px 16px; }
.trust { margin-top: 20px; padding: 12px 14px; background: #f9fafb; border-radius: 10px; color: #6b7280; font-size: 13px; line-height: 1.7; }
.confirm-mask { position: fixed; inset: 0; background: rgba(15, 23, 42, 0.45); display: flex; align-items: center; justify-content: center; z-index: 50; }
.confirm-box { width: min(520px, 92vw); background: #fff; border-radius: 14px; padding: 22px 24px; box-shadow: 0 18px 50px rgba(15, 23, 42, 0.28); }
.confirm-box h3 { margin: 0 0 12px; font-size: 18px; }
.confirm-line { margin: 6px 0; font-size: 14px; color: #1f2329; line-height: 1.6; }
.confirm-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 18px; }
@media (max-width: 720px) {
  .columns, .meta { grid-template-columns: 1fr; }
  .running { flex-wrap: wrap; }
}
</style>
