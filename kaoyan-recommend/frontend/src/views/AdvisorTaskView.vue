<template>
  <article class="doc" :class="[task && task.status, { degraded: task && task.degraded, refused: isRefusal }]">
    <nav class="doc-nav">
      <button class="back" @click="goBack"><span aria-hidden="true">←</span> 返回院校库</button>
      <button class="mini" @click="load(false)">刷新状态</button>
    </nav>

    <div v-if="loading && !task" class="sheet">正在读取任务状态…</div>

    <div v-else-if="fatal && !task" class="sheet">
      <p class="code">READ_FAILED</p>
      <h2>任务状态读取失败</h2>
      <p class="muted">{{ fatal }}</p>
      <button class="mini" @click="load(false)">重试读取</button>
    </div>

    <template v-else-if="task">
      <header class="doc-head">
        <div class="head-main">
          <p class="eyebrow">报考把握评估 · 决策记录</p>
          <h1>
            {{ task.input.target_university }}
            <span class="slash">/</span>
            {{ task.input.target_major }}
          </h1>
          <p class="sub">
            <span class="mono">{{ task.task_no }}</span>
            <span v-if="task.parent_task_no">由 {{ task.parent_task_no }} 重试生成</span>
            <span v-if="task.input.region">意向 {{ task.input.region }}</span>
          </p>
        </div>
        <div class="status" :class="task.status"><i></i>{{ task.status_text }}</div>
      </header>

      <dl class="ledger">
        <div>
          <dt>初试预估分</dt>
          <dd><b class="mono">{{ task.input.score }}</b> 分</dd>
        </div>
        <div>
          <dt>本科背景</dt>
          <dd class="ellipsis">{{ task.input.background || '未填写' }}</dd>
        </div>
        <div>
          <dt>结论来源</dt>
          <dd>{{ modelLabel }}</dd>
        </div>
        <div>
          <dt>模型调用</dt>
          <dd><b class="mono">{{ task.attempts }}</b> 次</dd>
        </div>
        <div>
          <dt>处理耗时</dt>
          <dd><b class="mono">{{ task.elapsed_seconds }}</b> 秒</dd>
        </div>
        <div>
          <dt>发起时间</dt>
          <dd class="mono small">{{ formatTime(task.created_at) }}</dd>
        </div>
      </dl>

      <div v-if="pollError" class="note note-warn">
        <b>状态刷新中断</b>
        <p>{{ pollError }} 任务仍在服务端执行，可点击右上角“刷新状态”继续查询。</p>
      </div>

      <!-- 等待 / 处理中：刻度扫描，不编造百分比 -->
      <section v-if="isRunning" class="running">
        <div class="scale is-idle">
          <div class="bands">
            <span class="b-no">不建议</span>
            <span class="b-risk">冲刺</span>
            <span class="b-match">稳妥</span>
            <span class="b-safe">保底</span>
          </div>
          <div class="track">
            <div class="scan"></div>
          </div>
        </div>
        <div class="running-body">
          <h2>{{ task.status === 'waiting' ? '已提交，等待处理' : '正在生成结论' }}</h2>
          <p>
            已等待 <b class="mono">{{ task.elapsed_seconds }}</b> 秒。模型不返回真实进度，
            这里只显示已等待时间，不编造百分比。
          </p>
          <p class="muted small">可以离开或刷新页面，任务编号会保留状态；重复提交会被幂等拦截。</p>
        </div>
        <button class="mini danger" @click="cancel">取消本次评估</button>
      </section>

      <!-- 已取消 -->
      <template v-if="task.status === 'cancelled'">
        <section class="sheet cancelled">
          <span class="watermark">已取消</span>
          <p class="code">CANCELLED</p>
          <h2>本次评估已取消</h2>
          <p>
            取消会立即停止页面等待。正在执行的模型调用无法强行中断；若它稍后返回，
            结果会被丢弃，不写入任务。
          </p>
          <p v-if="task.late_discarded" class="muted small">
            已确认：迟到的模型结果已丢弃，任务中没有混入新结果。
          </p>
          <p v-else class="muted small">若模型仍在运行，请稍后刷新状态查看是否已丢弃迟到结果。</p>
          <div class="actions">
            <button class="mini primary" @click="retry">重新发起评估</button>
            <button class="mini" @click="goBack">返回院校库</button>
          </div>
        </section>
      </template>

      <!-- 失败 -->
      <template v-if="task.status === 'failed'">
        <section class="sheet failed">
          <p class="code">{{ task.error.code }}</p>
          <h2>{{ task.error.message }}</h2>
          <p>当前状态：任务失败，本次没有得到完整的 AI 结论。可以重试，或转人工处理。</p>

          <div v-if="result" class="fallback">
            <p class="fallback-head">规则引擎降级结果（未经过模型解释）</p>
            <div class="fallback-body">
              <span class="seal-sm" :class="verdictClass(result.verdict)">{{ result.verdict }}</span>
              <span v-if="hasGap(result.gap)" class="mono">分差 {{ signed(result.gap) }}</span>
              <span class="muted small">{{ result.summary }}</span>
            </div>
            <p v-for="(r, i) in result.risks || []" :key="'fr' + i" class="risk-line">风险：{{ r }}</p>
            <p class="muted small">该结果来自规则阈值判断，不含检索引用，请以官网数据为准。</p>
          </div>

          <div class="actions">
            <button class="mini primary" @click="retry">重试</button>
            <button class="mini" @click="handoffOpen = !handoffOpen">转人工处理</button>
            <button class="mini" @click="goBack">返回院校库</button>
          </div>
        </section>
      </template>

      <!-- 成功 -->
      <template v-if="task.status === 'success' && result">
        <div v-if="task.degraded" class="note note-warn">
          <b>已降级为规则结论</b>
          <p>
            模型输出未通过程序校验（字段、结论、引用或数值核对），系统没有展示未经验证的模型内容，
            已回退到规则结论。
          </p>
        </div>

        <div v-if="task.abandoned" class="note note-info">
          <b>你已放弃本次结果</b>
          <p>记录仍保留用于审计，不会用于推荐。可以重新生成，或返回院校库重新选择。</p>
        </div>

        <!-- 拒答：没有可用依据时不编结论 -->
        <section v-if="isRefusal" class="refusal">
          <div class="refusal-mark">无依据</div>
          <div>
            <p class="eyebrow">REFUSED · 未给出结论</p>
            <h2>无法给出有依据的结论</h2>
            <p>{{ result.summary }}</p>
            <p class="muted small">
              系统没有调用模型编造答案。可更换院校 / 专业，或转人工咨询。
            </p>
          </div>
        </section>

        <template v-else>
          <!-- 结论 + 分差刻度 -->
          <section class="verdict">
            <div class="seal-col">
              <div class="seal" :class="verdictClass(display.verdict)">
                <span class="seal-top">程序判定</span>
                <strong>{{ display.verdict }}</strong>
                <span class="seal-foot">
                  <template v-if="hasGap(display.gap)">分差 {{ signed(display.gap) }}</template>
                  <template v-else>无分差</template>
                </span>
                <span v-if="edited" class="seal-edit">人工改稿</span>
              </div>
            </div>

            <div class="scale-col">
              <div class="scale">
                <div class="bands">
                  <span class="b-no">不建议</span>
                  <span class="b-risk">冲刺</span>
                  <span class="b-match">稳妥</span>
                  <span class="b-safe">保底</span>
                </div>
                <div class="track">
                  <span v-for="t in ticks" :key="t.v" class="tick" :style="{ left: t.pct + '%' }">
                    <i></i><em>{{ t.label }}</em>
                  </span>
                  <span class="pointer" :class="verdictClass(display.verdict)" :style="{ left: pointerPct + '%' }">
                    <b class="mono">{{ hasGap(display.gap) ? signed(display.gap) : '—' }}</b>
                  </span>
                </div>
              </div>
              <p class="summary">{{ display.summary }}</p>
              <p class="threshold">
                判定阈值 ≥ +15 保底 · 0 ~ +14 稳妥 · −10 ~ −1 冲刺 · &lt; −10 不建议
              </p>
              <p class="aigc-tag">{{ task.degraded ? '内容由规则引擎生成（未调用模型解释）' : 'AI 生成内容 · 模型仅生成解释，结论与阈值由规则判定' }}</p>
            </div>
          </section>

          <div class="blocks">
            <!-- 依据 -->
            <section class="block">
              <h2><span class="idx">01</span>依据</h2>
              <ol v-if="(display.reasons || []).length" class="reasons">
                <li v-for="(r, i) in display.reasons" :key="'r' + i">
                  <span class="li-no mono">{{ String(i + 1).padStart(2, '0') }}</span>
                  <span class="li-text">
                    <template v-for="(p, j) in segments(r)" :key="'p' + i + '-' + j">
                      <button
                        v-if="p.src"
                        type="button"
                        class="cite"
                        :class="{ dead: p.src > sources.length }"
                        @click="jump(p.src)"
                      >来源{{ p.src }}</button>
                      <span v-else>{{ p.text }}</span>
                    </template>
                  </span>
                </li>
              </ol>
              <p v-else class="muted small">无</p>

              <div v-if="(display.actions || []).length" class="actions-sub">
                <h3>下一步</h3>
                <ul>
                  <li v-for="(a, i) in display.actions" :key="'a' + i">{{ a }}</li>
                </ul>
              </div>

              <div v-if="(display.risks || []).length" class="actions-sub risks">
                <h3>风险</h3>
                <ul>
                  <li v-for="(r, i) in display.risks" :key="'k' + i">{{ r }}</li>
                </ul>
              </div>

              <div v-if="sources.length" class="sources">
                <h3>参考资料 <span class="muted mono">{{ sources.length }} 段</span></h3>
                <ol>
                  <li v-for="s in sources" :id="'src-' + digits(s.no)" :key="s.chunk_id">
                    <details>
                      <summary>
                        <span class="src-no mono">{{ s.no }}</span>
                        <span class="src-title">{{ s.title }}</span>
                      </summary>
                      <p class="src-meta">
                        定位：<span class="mono">{{ s.source }}</span><br />
                        片段：<span class="mono">{{ s.chunk_id }}</span>
                      </p>
                    </details>
                  </li>
                </ol>
                <p class="muted small">
                  正文中的 [来源n] 与上表编号一一对应；来源只给出定位，请到原始资料核对全文。
                </p>
              </div>
            </section>

            <!-- 校验 -->
            <section class="block">
              <h2><span class="idx">02</span>程序校验</h2>
              <table class="checks">
                <tbody>
                  <tr v-for="c in checkItems" :key="c.key">
                    <td class="mark" :class="checkState(c.key)">{{ checkState(c.key) === 'fail' ? '✗' : checkState(c.key) === 'pass' ? '✓' : '—' }}</td>
                    <td class="name">{{ c.label }}</td>
                    <td class="desc">{{ c.desc }}</td>
                  </tr>
                </tbody>
              </table>
              <ul v-if="(result.errors || []).length" class="errors">
                <li v-for="(e, i) in result.errors" :key="'e' + i">
                  <code>{{ errCode(e) }}</code><span>{{ errText(e) }}</span>
                </li>
              </ul>
              <p v-else class="muted small">
                五类校验全部通过后，模型结论才被展示；任一不通过即回退规则结论。
              </p>

              <!-- 实验11：不确定性画像（按层归因，取代单一置信度分数） -->
              <div v-if="result.uncertainty" class="uncertainty">
                <h3>不确定性画像 <span class="muted mono">按层归因</span></h3>
                <ul>
                  <li v-for="it in result.uncertainty.items" :key="'u' + it.layer">
                    <span class="dot" :class="it.level" />
                    <b>{{ it.name }}</b>
                    <span class="txt">{{ it.detail }}</span>
                  </li>
                </ul>
                <p class="muted small">
                  {{ result.uncertainty.summary }} 处置：{{ result.uncertainty.action }}
                </p>
              </div>

              <!-- 实验11：结论的失效条件（可证伪） -->
              <div v-if="(result.invalidations || []).length" class="invalidations">
                <h3>结论在什么情况下失效</h3>
                <ul>
                  <li v-for="(c, i) in result.invalidations" :key="'iv' + i">{{ c }}</li>
                </ul>
              </div>
            </section>

            <!-- 记录 -->
            <section class="block">
              <h2><span class="idx">03</span>记录</h2>
              <div class="records">
                <div><span>任务编号</span><b class="mono">{{ task.task_no }}</b></div>
                <div><span>模型</span><b>{{ task.model || '未记录' }}</b></div>
                <div><span>调用次数</span><b class="mono">{{ task.attempts }}</b></div>
                <div><span>端到端耗时</span><b class="mono">{{ task.elapsed_seconds }} s</b></div>
                <div><span>校验结论</span><b>{{ result.checks || '—' }}</b></div>
                <div><span>程序补齐</span><b class="mono">{{ (result.repairs || []).length }}</b></div>
                <div><span>结论状态</span><b>{{ task.degraded ? '规则降级' : '模型通过校验' }}</b></div>
                <div><span>人工保存</span><b class="mono">{{ task.saved_at ? formatTime(task.saved_at) : '—' }}</b></div>
              </div>
              <p v-if="(result.repairs || []).length" class="muted small">
                程序补齐记录：{{ (result.repairs || []).join('；') }}
              </p>
            </section>

            <!-- 相关经验（实验12：投稿式经验库，只展示、不参与判定） -->
            <section class="block community">
              <h2><span class="idx">04</span>相关经验
                <span class="tag">用户投稿 · 未参与本次判定</span>
              </h2>
              <ul v-if="(result.community || []).length" class="posts">
                <li v-for="p in result.community" :key="'post' + p.id">
                  <div class="post-head">
                    <b>{{ p.title }}</b>
                    <span class="mono">{{ p.nickname }} · {{ p.created_at }}</span>
                  </div>
                  <p>{{ p.body }}</p>
                  <span class="post-note">{{ p.note }}</span>
                </li>
              </ul>
              <p v-else class="muted small">该院校暂无通过审核的经验投稿。</p>

              <details class="post-form">
                <summary>我也要投稿（审核通过后才展示）</summary>
                <p class="muted small">仅展示经验，不参与判定；平台面向 18 周岁以上用户，请勿填写手机号、身份证号等个人信息（会自动脱敏）。</p>
                <div class="post-row">
                  <input v-model="post.title" maxlength="80" placeholder="标题，如：专业课复习节奏" />
                  <input v-model="post.nickname" maxlength="30" placeholder="昵称（可留空）" />
                </div>
                <textarea v-model="post.body" maxlength="2000" rows="4"
                          placeholder="只写准备方式与经验，不要写具体分数或“内部消息”；分数与线以官网公告为准。"></textarea>
                <div class="post-row">
                  <button class="primary" :disabled="postSending" @click="submitPost">
                    {{ postSending ? '提交中…' : '提交审核' }}
                  </button>
                  <span v-if="postMsg" class="muted small">{{ postMsg }}</span>
                </div>
              </details>
            </section>
          </div>

          <!-- 编辑 -->
          <div v-if="editOpen" class="editor">
            <h2>编辑并保存</h2>
            <p class="muted small">
              修改只写入“人工稿”，不改动 AI 原始结果；保存后页面按人工稿展示，并标记“人工改稿”。
            </p>
            <label>结论摘要<textarea v-model="editForm.summary" rows="3" /></label>
            <label>依据（每行一条）<textarea v-model="editForm.reasons" rows="3" /></label>
            <label>风险（每行一条）<textarea v-model="editForm.risks" rows="3" /></label>
            <label>建议（每行一条）<textarea v-model="editForm.actions" rows="3" /></label>
            <div class="actions">
              <button class="mini primary" :disabled="saving" @click="saveEdit">
                {{ saving ? '保存中…' : '保存修改' }}
              </button>
              <button class="mini" @click="editOpen = false">取消</button>
            </div>
          </div>

          <div v-if="confirmSave" class="mask">
            <div class="dialog">
              <p class="code">CONFIRM</p>
              <h3>确认保存修改稿</h3>
              <p class="dialog-line">
                对象：<span class="mono">{{ task.task_no }}</span>
                （{{ task.input.target_university }} {{ task.input.target_major }} {{ task.input.score }} 分）
              </p>
              <p class="dialog-line">
                写入：摘要 1 条、依据 {{ lines(editForm.reasons).length }} 条、
                风险 {{ lines(editForm.risks).length }} 条、建议 {{ lines(editForm.actions).length }} 条。
              </p>
              <p class="muted small">
                影响：覆盖已有 edited_json（如有），不修改 AI 原始结果 result_json；取消后原记录保持不变。
              </p>
              <div class="actions end">
                <button class="mini" @click="confirmSave = false">取消</button>
                <button class="mini primary" :disabled="saving" @click="doSave">确认保存</button>
              </div>
            </div>
          </div>

          <div class="actions end">
            <button class="mini" @click="retry">重新生成</button>
            <button class="mini" @click="openEdit">编辑并保存</button>
            <button class="mini" @click="handoffOpen = !handoffOpen">转人工处理</button>
            <button class="mini danger" @click="abandon">放弃结果</button>
            <button class="mini" @click="goBack">返回院校库</button>
          </div>
        </template>

        <div v-if="isRefusal" class="actions end">
          <button class="mini" @click="handoffOpen = !handoffOpen">转人工处理</button>
          <button class="mini" @click="goBack">返回院校库</button>
        </div>
      </template>

      <div v-if="task.handoff" class="note note-info">
        <b>已转人工处理</b>
        <p>时间：{{ formatTime(task.handoff_at) }}</p>
        <p v-if="task.handoff_note">备注：{{ task.handoff_note }}</p>
      </div>

      <div v-if="handoffOpen" class="editor">
        <h2>转人工处理</h2>
        <p class="muted small">
          AI 结果不确定或涉及重要决定时，可交给人工核对。备注会随任务一起保存。
        </p>
        <textarea v-model="handoffNote" rows="3" maxlength="500" placeholder="例如：报录比缺失，请老师帮忙核对官网数据" />
        <div class="actions">
          <button class="mini primary" :disabled="handing" @click="doHandoff">
            {{ handing ? '提交中…' : '提交转人工' }}
          </button>
          <button class="mini" @click="handoffOpen = false">取消</button>
        </div>
      </div>

      <footer class="doc-foot">
        <b>请核验</b>
        AI 结论可能不准确或不完整，尤其是报录比、招生人数等数据；请以院校研究生院官网为准。
        涉及重大决定时建议转人工或咨询老师。
      </footer>
    </template>
  </article>
</template>

<script setup>
import { computed, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http, { errMsg } from '../api'
import { submitContribPost } from '../contrib'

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
// 实验12：投稿表单（只写经验，不写分数）
const post = reactive({ title: '', nickname: '', body: '' })
const postSending = ref(false)
const postMsg = ref('')

async function submitPost() {
  if (postSending.value) return
  postMsg.value = ''
  if (!post.title.trim() || !post.body.trim()) {
    postMsg.value = '标题和正文都要填'
    return
  }
  postSending.value = true
  try {
    const r = await submitContribPost({
      title: post.title.trim(),
      nickname: post.nickname.trim(),
      body: post.body.trim(),
      university: task.value ? task.value.university : '',
      major: task.value ? task.value.major : '',
    })
    postMsg.value = '已提交（编号 ' + r.id + '），审核通过后会出现在这里'
    post.title = ''
    post.body = ''
  } catch (e) {
    postMsg.value = errMsg(e, '提交失败，请稍后重试')
  } finally {
    postSending.value = false
  }
}

let timer = null
let pollFails = 0
let alive = true

const result = computed(() => task.value && task.value.result)
const edited = computed(() => task.value && task.value.edited)
const isRunning = computed(() => task.value && ['waiting', 'processing'].includes(task.value.status))
const isRefusal = computed(() => result.value && ['no_data', 'out_of_scope'].includes(result.value.status))
const sources = computed(() => (result.value && result.value.sources) || [])

const modelLabel = computed(() => {
  if (!task.value) return '—'
  if (task.value.degraded) return '规则引擎（降级）'
  return task.value.model || '规则引擎（待调用）'
})

const display = computed(() => {
  const base = result.value || {}
  const ed = edited.value
  if (!ed) {
    return { ...base, reasons: base.reasons || [], risks: base.risks || [], actions: base.actions || [] }
  }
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
const hasGap = (n) => n !== null && n !== undefined && !Number.isNaN(Number(n))

// 刻度尺：-30 ~ +30，指针随分差移动（超出范围时贴边）
const ticks = [
  { v: -30, pct: 4, label: '−30' },
  { v: -10, pct: 33.3, label: '−10' },
  { v: 0, pct: 50, label: '0' },
  { v: 15, pct: 75, label: '+15' },
  { v: 30, pct: 96, label: '+30' },
]
const pointerPct = computed(() => {
  const g = Number(display.value.gap)
  if (!hasGap(display.value.gap)) return 50
  return Math.min(97, Math.max(3, ((g + 30) / 60) * 100))
})

const CHECK_ITEMS = [
  { key: 'schema', label: '字段完整', desc: '必需字段齐全，类型正确' },
  { key: 'enum', label: '结论枚举', desc: '保底 / 稳妥 / 冲刺 / 不建议' },
  { key: 'verdict', label: '结论一致', desc: '与分差规则判定一致' },
  { key: 'citation', label: '引用有效', desc: '来源编号在检索结果范围内' },
  { key: 'grounding', label: '数字可溯', desc: '正文数字可回溯到院校数据' },
]
const checkItems = CHECK_ITEMS
const checkState = (key) => {
  const r = result.value
  if (!r) return 'na'
  if (r.checks === '规则引擎（降级）') return 'na'
  const errs = r.errors || []
  if (!errs.length) return 'pass'
  return errs.some((e) => String(e).startsWith(key + ':')) ? 'fail' : 'pass'
}
const errCode = (e) => String(e).split(':')[0]
const errText = (e) => String(e).split(':').slice(1).join(':').trim() || '—'

// 把 [来源n] 渲染成可点击的角标
const segments = (text) => String(text || '')
  .split(/(\[来源\d+\])/)
  .filter((s) => s !== '')
  .map((s) => {
    const m = s.match(/^\[来源(\d+)\]$/)
    return m ? { src: Number(m[1]), text: s } : { text: s }
  })
const digits = (s) => String(s || '').replace(/\D/g, '')
const jump = (n) => {
  const el = document.getElementById('src-' + n)
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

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
/* ---------- 版心与排版 ---------- */
.doc {
  max-width: 940px;
  margin: 26px auto 72px;
  padding: 0 20px;
  color: var(--ink);
}

.doc-nav {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 22px;
}

.back {
  border: none;
  background: none;
  padding: 0;
  color: var(--ink-3);
  font-size: 13px;
  font-family: inherit;
  cursor: pointer;
  letter-spacing: 0.02em;
}

.back:hover {
  color: var(--primary);
}

.mini {
  border: 1px solid var(--line-strong);
  background: var(--surface);
  border-radius: var(--radius);
  padding: 6px 13px;
  font-size: 12.5px;
  font-family: inherit;
  color: var(--ink-2);
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}

.mini:hover {
  border-color: #98a2b3;
  background: var(--surface-2);
}

.mini.primary {
  background: var(--primary);
  border-color: var(--primary);
  color: #fff;
}

.mini.primary:hover {
  background: var(--primary-2);
  border-color: var(--primary-2);
}

.mini.primary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.mini.danger {
  border-color: #f2c9c3;
  color: var(--danger);
}

.mini.danger:hover {
  background: #fef3f2;
}

/* ---------- 页头 ---------- */
.doc-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 20px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--ink);
}

.eyebrow {
  margin: 0 0 10px;
  font-size: 11px;
  letter-spacing: 0.16em;
  color: var(--ink-3);
  text-transform: uppercase;
}

.doc-head h1 {
  margin: 0;
  font-family: var(--serif);
  font-size: 27px;
  font-weight: 700;
  letter-spacing: 0.01em;
  line-height: 1.35;
}

.slash {
  color: var(--line-strong);
  font-weight: 400;
  padding: 0 2px;
}

.sub {
  margin: 8px 0 0;
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  font-size: 12px;
  color: var(--ink-3);
}

.sub .mono {
  letter-spacing: 0.04em;
  color: var(--ink-2);
}

.status {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  letter-spacing: 0.04em;
  padding: 5px 11px;
  border: 1px solid var(--line-strong);
  border-radius: 3px;
  color: var(--ink-2);
  background: var(--surface);
  font-variant-numeric: tabular-nums;
}

.status i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ink-3);
}

.status.waiting i {
  background: #98a2b3;
}

.status.processing i {
  background: var(--primary-2);
  animation: pulse 1.4s ease-in-out infinite;
}

.status.success i {
  background: var(--ok);
}

.status.failed i {
  background: var(--danger);
}

.status.cancelled i {
  background: #b4b9c1;
}

@keyframes pulse {
  50% {
    opacity: 0.25;
  }
}

/* ---------- 档案条 ---------- */
.ledger {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  margin: 18px 0 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.ledger > div {
  padding: 11px 16px;
  border-right: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  min-width: 0;
}

.ledger > div:nth-child(3n) {
  border-right: none;
}

.ledger > div:nth-last-child(-n + 3) {
  border-bottom: none;
}

.ledger dt {
  font-size: 11.5px;
  color: var(--ink-3);
  letter-spacing: 0.04em;
  margin-bottom: 3px;
}

.ledger dd {
  margin: 0;
  font-size: 13.5px;
  color: var(--ink);
}

.ledger dd.mono {
  font-size: 12.5px;
  color: var(--ink-2);
}

.ledger dd.small {
  font-size: 12px;
}

.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* ---------- 提示 ---------- */
.note {
  border: 1px solid var(--line);
  border-left: 3px solid var(--line-strong);
  border-radius: var(--radius);
  padding: 12px 16px;
  margin-bottom: 18px;
  font-size: 13px;
  line-height: 1.75;
  background: var(--surface);
}

.note b {
  display: block;
  margin-bottom: 3px;
  font-size: 12.5px;
  letter-spacing: 0.03em;
}

.note p {
  margin: 4px 0 0;
}

.note-warn {
  background: #fdf8ef;
  border-color: #f0e4cd;
  border-left-color: var(--amber);
  color: #7a4a10;
}

.note-info {
  background: #f5f8f7;
  border-left-color: var(--primary-2);
  color: var(--ink-2);
}

.muted {
  color: var(--ink-3);
}

.small {
  font-size: 12px;
}

.mono {
  font-family: var(--mono);
  font-variant-numeric: tabular-nums;
}

/* ---------- 状态页 ---------- */
.sheet {
  position: relative;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 22px 24px;
  margin-bottom: 18px;
  overflow: hidden;
}

.sheet h2 {
  margin: 0 0 8px;
  font-size: 17px;
}

.sheet p {
  font-size: 13.5px;
  line-height: 1.8;
  color: var(--ink-2);
  margin: 6px 0;
}

.sheet .actions {
  margin: 16px 0 0;
}

.code {
  margin: 0 0 8px !important;
  font-family: var(--mono);
  font-size: 11px !important;
  letter-spacing: 0.14em;
  color: var(--ink-3) !important;
}

.sheet.failed {
  border-left: 3px solid var(--danger);
}

.sheet.cancelled {
  border-left: 3px solid #b4b9c1;
  padding-right: 250px;
}

.watermark {
  position: absolute;
  right: 14px;
  top: 50%;
  transform: translateY(-50%) rotate(-11deg);
  font-family: var(--serif);
  font-size: 62px;
  font-weight: 700;
  color: rgba(29, 41, 57, 0.07);
  letter-spacing: 0.08em;
  pointer-events: none;
  user-select: none;
}

.fallback {
  margin-top: 16px;
  padding: 14px 16px;
  border: 1px dashed #f0e4cd;
  border-radius: var(--radius);
  background: #fdf8ef;
}

.fallback-head {
  margin: 0 0 8px !important;
  font-size: 12px !important;
  letter-spacing: 0.04em;
  color: var(--amber) !important;
  font-weight: 600;
}

.fallback-body {
  display: flex;
  align-items: baseline;
  gap: 12px;
  flex-wrap: wrap;
}

.risk-line {
  margin: 4px 0 !important;
  font-size: 12.5px !important;
  color: #7a4a10 !important;
}

/* ---------- 等待中：刻度扫描 ---------- */
.running {
  display: grid;
  grid-template-columns: 1fr;
  gap: 16px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 22px 24px;
  margin-bottom: 18px;
}

.running-body h2 {
  margin: 0 0 6px;
  font-size: 16px;
}

.running-body p {
  margin: 4px 0;
  font-size: 13px;
  color: var(--ink-2);
  line-height: 1.75;
}

.running .mini.danger {
  justify-self: start;
}

.scale {
  width: 100%;
}

.bands {
  display: flex;
  font-size: 10.5px;
  letter-spacing: 0.06em;
  color: var(--ink-3);
  margin-bottom: 6px;
}

.bands span {
  border-left: 1px solid var(--line);
  padding-left: 7px;
}

.bands .b-no {
  flex: 33.3;
  color: #8a2318;
}

.bands .b-risk {
  flex: 16.7;
  color: #7a4a10;
}

.bands .b-match {
  flex: 25;
  color: var(--primary-2);
}

.bands .b-safe {
  flex: 25;
  color: var(--ok);
}

.track {
  position: relative;
  margin-top: 26px;
  height: 8px;
  border-radius: 1px;
  background: linear-gradient(
    90deg,
    #e6cfc9 0%,
    #e6cfc9 33.2%,
    #ffffff 33.2%,
    #ffffff 33.5%,
    #ecdcbe 33.5%,
    #ecdcbe 49.8%,
    #ffffff 49.8%,
    #ffffff 50.1%,
    #c9d9d3 50.1%,
    #c9d9d3 74.8%,
    #ffffff 74.8%,
    #ffffff 75.1%,
    #b9d8c6 75.1%,
    #b9d8c6 100%
  );
}

.scale.is-idle .track {
  height: 8px;
  background: repeating-linear-gradient(
    90deg,
    #eef0f2 0 10px,
    #f8f8f7 10px 20px
  );
}

.scan {
  position: absolute;
  top: -5px;
  bottom: -5px;
  width: 2px;
  background: var(--accent);
  animation: scan 2.6s ease-in-out infinite;
}

@keyframes scan {
  0% {
    left: 2%;
    opacity: 0.2;
  }
  50% {
    left: 96%;
    opacity: 1;
  }
  100% {
    left: 2%;
    opacity: 0.2;
  }
}

/* ---------- 结论 + 刻度 ---------- */
.verdict {
  display: grid;
  grid-template-columns: 196px 1fr;
  gap: 28px;
  align-items: start;
  padding: 26px 24px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  margin-bottom: 16px;
}

.degraded .verdict {
  background: #fffdf9;
}

.seal-col {
  text-align: center;
}

.seal {
  position: relative;
  width: 132px;
  height: 132px;
  margin: 2px auto 10px;
  border: 2px solid var(--primary);
  border-radius: 3px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  transform: rotate(-2.5deg);
  color: var(--primary);
  background: rgba(15, 61, 62, 0.03);
}

.seal::after {
  content: "";
  position: absolute;
  inset: 4px;
  border: 1px solid currentColor;
  opacity: 0.35;
  border-radius: 2px;
}

.seal-top {
  font-size: 9.5px;
  letter-spacing: 0.22em;
  opacity: 0.75;
}

.seal strong {
  font-family: var(--serif);
  font-size: 34px;
  font-weight: 700;
  letter-spacing: 0.1em;
  line-height: 1.15;
  text-indent: 0.1em;
}

.seal-foot {
  font-family: var(--mono);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0;
  white-space: nowrap;
  opacity: 0.85;
}

.seal-edit {
  position: absolute;
  bottom: -9px;
  right: -8px;
  font-size: 9.5px;
  letter-spacing: 0.08em;
  padding: 1px 5px;
  background: #f4ecfa;
  color: #6d28d9;
  border: 1px solid #e4d3f5;
  border-radius: 2px;
}

.seal.safe {
  border-color: var(--ok);
  color: var(--ok);
  background: rgba(6, 118, 71, 0.035);
}

.seal.match {
  border-color: var(--primary);
  color: var(--primary);
}

.seal.risk {
  border-color: var(--amber);
  color: var(--amber);
  background: rgba(180, 83, 9, 0.04);
}

.seal.no {
  border-color: var(--danger);
  color: var(--danger);
  background: rgba(180, 35, 24, 0.035);
}

.seal.unknown {
  border-color: var(--line-strong);
  color: var(--ink-3);
}

.seal-sm {
  display: inline-block;
  border: 1.5px solid var(--primary);
  border-radius: 2px;
  padding: 1px 8px;
  font-family: var(--serif);
  font-weight: 700;
  font-size: 14px;
  letter-spacing: 0.06em;
  color: var(--primary);
}

.seal-sm.safe {
  border-color: var(--ok);
  color: var(--ok);
}

.seal-sm.risk {
  border-color: var(--amber);
  color: var(--amber);
}

.seal-sm.no {
  border-color: var(--danger);
  color: var(--danger);
}

.threshold {
  margin: 14px 0 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--ink-3);
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.01em;
}

.aigc-tag {
  margin: 4px 0 0;
  font-size: 11px;
  color: #6d28d9;
}

.scale-col {
  min-width: 0;
}

.scale-col .summary {
  margin: 26px 0 0;
  font-size: 14px;
  line-height: 1.9;
  color: var(--ink);
}

.tick {
  position: absolute;
  top: 9px;
  transform: translateX(-50%);
  display: flex;
  flex-direction: column;
  align-items: center;
}

.tick i {
  width: 1px;
  height: 5px;
  background: var(--line-strong);
}

.tick em {
  font-family: var(--mono);
  font-style: normal;
  font-size: 10px;
  color: var(--ink-3);
  margin-top: 3px;
  font-variant-numeric: tabular-nums;
}

.pointer {
  position: absolute;
  top: -20px;
  transform: translateX(-50%);
  display: flex;
  flex-direction: column;
  align-items: center;
  transition: left 0.5s ease;
}

.pointer b {
  font-size: 12px;
  font-weight: 600;
  color: var(--ink);
  padding: 1px 6px;
  border-radius: 2px;
  background: var(--surface);
  border: 1px solid var(--line-strong);
  white-space: nowrap;
}

.pointer::after {
  content: "";
  width: 0;
  height: 0;
  border-left: 4px solid transparent;
  border-right: 4px solid transparent;
  border-top: 6px solid var(--ink);
  margin-top: 2px;
}

.pointer.safe::after {
  border-top-color: var(--ok);
}

.pointer.match::after {
  border-top-color: var(--primary);
}

.pointer.risk::after {
  border-top-color: var(--amber);
}

.pointer.no::after {
  border-top-color: var(--danger);
}

/* ---------- 三段式正文 ---------- */
.blocks {
  display: grid;
  gap: 14px;
}

.block {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 20px 22px;
}

.block h2 {
  margin: 0 0 14px;
  font-size: 13px;
  letter-spacing: 0.1em;
  color: var(--ink-2);
  display: flex;
  align-items: center;
  gap: 10px;
  font-weight: 600;
}

.block h2::after {
  content: "";
  flex: 1;
  height: 1px;
  background: var(--line);
}

.idx {
  font-family: var(--mono);
  font-size: 11px;
  color: var(--accent);
  letter-spacing: 0.08em;
}

.reasons {
  list-style: none;
  margin: 0;
  padding: 0;
  counter-reset: none;
}

.reasons li {
  display: flex;
  gap: 12px;
  padding: 9px 0;
  border-bottom: 1px dotted var(--line);
  font-size: 13.5px;
  line-height: 1.8;
  color: var(--ink);
}

.reasons li:last-child {
  border-bottom: none;
  padding-bottom: 2px;
}

.li-no {
  flex: none;
  font-size: 11px;
  color: var(--ink-3);
  padding-top: 4px;
  letter-spacing: 0.04em;
}

.li-text {
  min-width: 0;
}

.cite {
  display: inline-block;
  font-family: inherit;
  border: 1px solid #d8e4e0;
  background: var(--primary-soft);
  color: var(--primary);
  border-radius: 2px;
  padding: 0 5px;
  margin: 0 2px;
  font-size: 10.5px;
  letter-spacing: 0.02em;
  vertical-align: 1px;
  cursor: pointer;
  border-bottom: 1px solid #d8e4e0;
}

.cite:hover {
  background: #e2eeea;
}

.cite.dead {
  background: #fef3f2;
  border-color: #f4d3cd;
  color: var(--danger);
}

.actions-sub {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
}

.actions-sub h3 {
  margin: 0 0 6px;
  font-size: 11.5px;
  letter-spacing: 0.08em;
  color: var(--ink-3);
  font-weight: 600;
}

.actions-sub ul {
  margin: 0;
  padding-left: 18px;
  font-size: 13px;
  line-height: 1.85;
  color: var(--ink-2);
}

.actions-sub.risks ul {
  color: #7a4a10;
}

.sources {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
}

.sources h3 {
  margin: 0 0 8px;
  font-size: 11.5px;
  letter-spacing: 0.08em;
  color: var(--ink-3);
  font-weight: 600;
}

.sources h3 .mono {
  letter-spacing: 0;
  font-weight: 400;
}

.sources ol {
  list-style: none;
  margin: 0;
  padding: 0;
}

.sources li {
  border-bottom: 1px dotted var(--line);
}

.sources li:last-child {
  border-bottom: none;
}

.sources summary {
  cursor: pointer;
  padding: 7px 0;
  font-size: 12.5px;
  display: flex;
  gap: 10px;
  align-items: baseline;
  list-style: none;
  color: var(--ink-2);
}

.sources summary::-webkit-details-marker {
  display: none;
}

.sources summary:hover {
  color: var(--primary);
}

.src-no {
  flex: none;
  font-size: 10.5px;
  color: var(--primary);
}

.src-title {
  min-width: 0;
}

.src-meta {
  margin: 0 0 10px;
  padding-left: 46px;
  font-size: 11.5px;
  line-height: 1.8;
  color: var(--ink-3);
  word-break: break-all;
}

.sources > p {
  margin: 10px 0 0;
}

/* 校验表 */
.checks {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}

.checks td {
  padding: 8px 0;
  border-bottom: 1px dotted var(--line);
  vertical-align: middle;
}

.checks tr:last-child td {
  border-bottom: none;
}

.checks .mark {
  width: 26px;
  font-family: var(--mono);
  font-size: 13px;
  text-align: center;
}

.mark.pass {
  color: var(--ok);
}

.mark.fail {
  color: var(--danger);
}

.mark.na {
  color: var(--ink-3);
}

.checks .name {
  width: 96px;
  color: var(--ink);
}

.checks .desc {
  color: var(--ink-3);
  font-size: 11.5px;
}

/* 不确定性画像（实验11） */
.uncertainty {
  margin-top: 14px;
  padding-top: 10px;
  border-top: 1px dotted var(--line);
}

.uncertainty h3,
.invalidations h3 {
  margin: 0 0 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink);
}

.uncertainty ul,
.invalidations ul {
  list-style: none;
  margin: 0;
  padding: 0;
}

.uncertainty li {
  display: flex;
  align-items: baseline;
  gap: 6px;
  padding: 3px 0;
  font-size: 12px;
  color: var(--ink-2);
}

.uncertainty li b {
  flex: none;
  font-weight: 600;
  color: var(--ink);
}

.uncertainty li .txt {
  color: var(--ink-3);
  font-size: 11.5px;
}

.uncertainty .dot {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--ok);
  transform: translateY(-1px);
}

.uncertainty .dot.warn {
  background: #c98a2b;
}

.uncertainty .dot.block {
  background: var(--danger);
}

.invalidations {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dotted var(--line);
}

.invalidations li {
  position: relative;
  padding: 3px 0 3px 12px;
  font-size: 12px;
  color: var(--ink-2);
}

.invalidations li::before {
  content: "";
  position: absolute;
  left: 0;
  top: 9px;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--ink-3);
}

.errors {
  list-style: none;
  margin: 12px 0 0;
  padding: 10px 12px;
  background: #fdf5f4;
  border: 1px solid #f2d8d4;
  border-radius: var(--radius);
}

.errors li {
  display: flex;
  gap: 10px;
  font-size: 12px;
  line-height: 1.75;
  color: #8a2318;
  padding: 3px 0;
}

.errors code {
  flex: none;
  font-family: var(--mono);
  font-size: 10.5px;
  letter-spacing: 0.06em;
  padding: 1px 5px;
  border: 1px solid #f2d8d4;
  border-radius: 2px;
  background: #fff;
  align-self: flex-start;
  margin-top: 3px;
}

/* 记录 */
.records {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 28px;
}

.records > div {
  display: grid;
  grid-template-columns: 74px 1fr;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px dotted var(--line);
  font-size: 12.5px;
}

.records span {
  color: var(--ink-3);
}

.records b {
  font-weight: 500;
  color: var(--ink);
  word-break: break-all;
}

/* ---------- 拒答 ---------- */
.refusal {
  display: grid;
  grid-template-columns: 132px 1fr;
  gap: 24px;
  align-items: center;
  background: var(--surface);
  border: 1px solid var(--line);
  border-left: 3px solid var(--amber);
  border-radius: var(--radius);
  padding: 24px;
  margin-bottom: 16px;
}

.refusal-mark {
  width: 92px;
  height: 92px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 2px solid var(--amber);
  border-radius: 3px;
  font-family: var(--serif);
  font-size: 19px;
  letter-spacing: 0.12em;
  color: var(--amber);
  transform: rotate(-4deg);
  text-indent: 0.12em;
}

.refusal h2 {
  margin: 0 0 8px;
  font-size: 17px;
}

.refusal p {
  margin: 6px 0;
  font-size: 13.5px;
  line-height: 1.85;
  color: var(--ink-2);
}

/* ---------- 编辑 / 弹窗 ---------- */
.editor {
  margin-top: 14px;
  padding: 18px 20px;
  background: var(--surface-2);
  border: 1px solid var(--line);
  border-radius: var(--radius);
}

.editor h2 {
  margin: 0 0 6px;
  font-size: 13px;
  letter-spacing: 0.1em;
  color: var(--ink-2);
}

.editor label {
  display: block;
  font-size: 12px;
  color: var(--ink-3);
  margin-bottom: 10px;
}

.editor textarea {
  display: block;
  width: 100%;
  margin-top: 5px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  padding: 8px 10px;
  font-size: 13.5px;
  font-family: inherit;
  line-height: 1.7;
  color: var(--ink);
  background: #fff;
  resize: vertical;
}

.editor textarea:focus {
  outline: none;
  border-color: var(--primary-2);
  box-shadow: 0 0 0 3px rgba(15, 61, 62, 0.1);
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 18px 0 4px;
}

.actions.end {
  justify-content: flex-end;
}

.mask {
  position: fixed;
  inset: 0;
  background: rgba(29, 41, 57, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
  padding: 20px;
}

.dialog {
  width: min(520px, 94vw);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 22px 24px;
  box-shadow: 0 16px 40px rgba(16, 24, 40, 0.16);
}

.dialog h3 {
  margin: 0 0 12px;
  font-size: 16px;
}

.dialog-line {
  margin: 6px 0;
  font-size: 13px;
  line-height: 1.75;
  color: var(--ink-2);
}

/* ---------- 页脚声明 ---------- */
.doc-foot {
  margin-top: 26px;
  padding: 14px 16px;
  border: 1px solid var(--line);
  border-left: 3px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface-2);
  font-size: 12px;
  line-height: 1.85;
  color: var(--ink-3);
}

.doc-foot b {
  display: block;
  color: var(--ink-2);
  font-size: 11.5px;
  letter-spacing: 0.08em;
  margin-bottom: 3px;
}

/* ---------- 响应式 ---------- */
@media (max-width: 780px) {
  .ledger {
    grid-template-columns: 1fr 1fr;
  }

  .ledger > div {
    border-right: 1px solid var(--line);
    border-bottom: 1px solid var(--line);
  }

  .ledger > div:nth-child(3n) {
    border-right: 1px solid var(--line);
  }

  .ledger > div:nth-child(2n) {
    border-right: none;
  }

  .ledger > div:nth-last-child(-n + 2) {
    border-bottom: none;
  }

  .verdict {
    grid-template-columns: 1fr;
    gap: 20px;
  }

  .seal-col {
    display: flex;
    align-items: center;
    gap: 18px;
    text-align: left;
  }

  .seal {
    margin: 0;
    flex: none;
  }

  .records {
    grid-template-columns: 1fr;
  }

  .refusal {
    grid-template-columns: 1fr;
  }
}

/* 相关经验（实验12：投稿式经验库） */
.community .tag {
  margin-left: 8px;
  padding: 1px 7px;
  border: 1px solid var(--line);
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 500;
  color: var(--ink-3);
  vertical-align: 2px;
}

.posts {
  list-style: none;
  margin: 0;
  padding: 0;
}

.posts li {
  padding: 10px 0 12px;
  border-bottom: 1px dotted var(--line);
}

.posts li:last-child {
  border-bottom: none;
}

.post-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.post-head b {
  font-size: 12.5px;
  color: var(--ink);
}

.post-head span {
  flex: none;
  font-size: 11px;
  color: var(--ink-3);
}

.posts p {
  margin: 6px 0 4px;
  font-size: 12px;
  line-height: 1.75;
  color: var(--ink-2);
}

.post-note {
  font-size: 10.5px;
  color: var(--ink-3);
}

.post-form {
  margin-top: 10px;
  border-top: 1px dotted var(--line);
  padding-top: 10px;
}

.post-form summary {
  cursor: pointer;
  font-size: 11.5px;
  color: var(--ink-3);
}

.post-row {
  display: flex;
  gap: 8px;
  margin: 8px 0;
}

.post-row input {
  flex: 1;
  min-width: 0;
  padding: 6px 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  font-size: 12px;
  background: #fff;
}

.post-form textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  font-size: 12px;
  line-height: 1.7;
  font-family: inherit;
  resize: vertical;
}
</style>
