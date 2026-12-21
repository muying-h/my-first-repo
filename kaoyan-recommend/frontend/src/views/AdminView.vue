<template>
  <section class="review">
    <header class="head">
      <div>
        <p class="eyebrow">审核台 · 只有管理员能进</p>
        <h1>投稿审核</h1>
        <p class="sub">通过后才展示在论坛与结果页；审核人与审核意见会留痕。普通用户仍然匿名，不需要登录。</p>
      </div>
      <button v-if="token" class="ghost" @click="logout">退出登录</button>
    </header>

    <form v-if="!token" class="card login" @submit.prevent="login">
      <h2>管理员登录</h2>
      <label>用户名<input v-model="loginForm.username" autocomplete="username" /></label>
      <label>密码<input v-model="loginForm.password" type="password" autocomplete="current-password" /></label>
      <p v-if="tip" class="tip bad">{{ tip }}</p>
      <button class="primary" :disabled="busy">{{ busy ? '登录中…' : '登录' }}</button>
      <p class="hint">演示账号 reviewer / Kaoyan@2026（首次启动自动创建）；如需修改，在后端执行：python manage.py create_reviewer 用户名 密码</p>
    </form>

    <template v-else>
      <div class="bar">
        <div class="tabs">
          <button v-for="t in tabs" :key="t.value" :class="{ on: status === t.value }"
            @click="setStatus(t.value)">
            {{ t.label }}<span v-if="counts[t.value] !== undefined" class="num">{{ counts[t.value] }}</span>
          </button>
        </div>
        <div class="bar-right">
          <span v-if="counts.open_reports" class="reports-badge">待处理举报 {{ counts.open_reports }}</span>
          <button class="ghost small" @click="load">刷新</button>
        </div>
      </div>

      <p v-if="tip" class="tip" :class="{ bad: tipBad }">{{ tip }}</p>
      <p v-if="error" class="tip bad">{{ error }}</p>

      <article v-for="p in posts" :key="p.id" class="card post">
        <div class="post-head">
          <span class="badge">{{ p.category_label }}</span>
          <span class="state" :class="p.status">{{ p.status_label }}</span>
          <span class="meta">{{ p.nickname }} · {{ p.university || '未填院校' }} {{ p.major }} · {{ p.created_at }}</span>
        </div>
        <h2>{{ p.title }}</h2>
        <p class="text">{{ p.body }}</p>
        <p v-if="p.reviewed_by" class="audit">审核人：{{ p.reviewed_by }} · {{ p.reviewed_at }}
          <template v-if="p.review_note"> · 意见：{{ p.review_note }}</template></p>
        <p v-if="p.refunded_coins" class="audit">已退回研币：{{ p.refunded_coins }} 枚</p>
        <div v-if="p.report_count" class="reports">
          <b>被举报 {{ p.report_count }} 次：</b>
          <span v-for="(r, i) in p.reports" :key="i" class="report-item">
            {{ r.reason_label }}<template v-if="r.detail">（{{ r.detail }}）</template>
          </span>
        </div>
        <div v-if="p.status === 'pending' || p.status === 'approved'" class="actions">
          <input v-model="notes[p.id]" class="note" maxlength="200"
            :placeholder="p.status === 'approved' ? '下架/驳回原因（必填）' : '审核意见（驳回必填）'" />
          <button v-if="p.status === 'pending'" class="ok" :disabled="busyId === p.id" @click="act(p, 'approve')">通过</button>
          <button class="no" :disabled="busyId === p.id" @click="act(p, 'reject')">{{ p.status === 'approved' ? '驳回下架' : '驳回' }}</button>
        </div>
      </article>
      <p v-if="!posts.length && !error" class="empty">这个状态下没有投稿。</p>
    </template>
  </section>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { adminLogin, adminLogout, fetchAdminPosts, getAdminToken, reviewPost, setAdminToken } from '../contrib'
import { errMsg } from '../api'

const tabs = [
  { value: 'pending', label: '待审核' },
  { value: 'approved', label: '已通过' },
  { value: 'rejected', label: '已驳回' },
]
const token = ref(getAdminToken())
const status = ref('pending')
const posts = ref([])
const counts = ref({})
const error = ref('')
const tip = ref('')
const tipBad = ref(false)
const busy = ref(false)
const busyId = ref(null)
const loginForm = reactive({ username: '', password: '' })
const notes = reactive({})

async function login() {
  tip.value = ''
  busy.value = true
  try {
    const r = await adminLogin(loginForm.username.trim(), loginForm.password)
    setAdminToken(r.token)
    token.value = r.token
    loginForm.password = ''
    await load()
  } catch (e) {
    tip.value = errMsg(e, '登录失败')
  } finally {
    busy.value = false
  }
}

async function logout() {
  try { await adminLogout() } catch (e) { /* 网络失败也清本地 */ }
  setAdminToken('')
  token.value = ''
  posts.value = []
}

function setStatus(v) {
  status.value = v
  load()
}

async function load() {
  error.value = ''
  try {
    const r = await fetchAdminPosts(status.value)
    posts.value = r.results || []
    counts.value = r.counts || {}
  } catch (e) {
    if (e && e.response && e.response.status === 401) {
      setAdminToken('')
      token.value = ''
      tip.value = '登录已失效，请重新登录'
      tipBad.value = true
      return
    }
    error.value = errMsg(e, '加载失败，请确认后端已启动')
  }
}

async function act(p, action) {
  const note = (notes[p.id] || '').trim()
  if (action === 'reject' && !note) {
    tip.value = '驳回请填写原因'
    tipBad.value = true
    return
  }
  busyId.value = p.id
  tip.value = ''
  try {
    const r = await reviewPost(p.id, action, note)
    const extra = action === 'reject' && r.refunded_coins ? `，已退回 ${r.refunded_coins} 枚研币` : ''
    tip.value = action === 'approve' ? `已通过《${r.title}》` : `已驳回《${r.title}》${extra}`
    tipBad.value = false
    await load()
  } catch (e) {
    tip.value = errMsg(e, '操作失败，请稍后再试')
    tipBad.value = true
  } finally {
    busyId.value = null
  }
}

onMounted(() => {
  if (token.value) load()
})
</script>

<style scoped>
.review { max-width: 980px; margin: 0 auto; padding: 32px 20px 60px; }
.head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; }
.eyebrow { color: #b4451f; font-size: 12px; letter-spacing: 2px; margin: 0 0 6px; }
h1 { margin: 0 0 6px; font-size: 28px; color: #0f172a; }
.sub { color: #55606b; margin: 0; font-size: 13px; line-height: 1.6; }
.card { background: #fff; border: 1px solid #e3e8e6; border-radius: 6px; padding: 18px; }
.login { max-width: 380px; margin: 28px auto 0; }
.login h2 { margin: 0 0 12px; font-size: 18px; color: #0f3d3e; }
.login label { display: block; font-size: 12px; color: #55606b; margin-top: 10px; }
input { width: 100%; box-sizing: border-box; margin-top: 6px; border: 1px solid #d8ded9;
  border-radius: 6px; padding: 9px 10px; font: inherit; }
.ghost { border: 1px solid #0f3d3e; color: #0f3d3e; background: #fff;
  border-radius: 6px; padding: 9px 16px; cursor: pointer; white-space: nowrap; }
.ghost.small { padding: 6px 12px; font-size: 12px; }
.primary { margin-top: 14px; width: 100%; background: #0f3d3e; color: #fff; border: 0;
  border-radius: 6px; padding: 10px 20px; cursor: pointer; }
.primary:disabled { opacity: .6; }
.hint { font-size: 11px; color: #8a938d; margin: 12px 0 0; line-height: 1.6; }
.bar { display: flex; justify-content: space-between; align-items: center; margin: 18px 0 12px; }
.bar-right { display: flex; align-items: center; gap: 10px; }
.reports-badge { background: #fbeeee; color: #b4451f; border-radius: 4px; font-size: 12px; padding: 4px 10px; }
.reports { margin: 10px 0 0; padding: 8px 10px; background: #fdf6f4; border-radius: 6px;
  font-size: 12px; color: #7a3a1f; line-height: 1.7; }
.report-item { display: inline-block; margin-right: 10px; }
.tabs button { border: 0; background: none; color: #55606b; padding: 6px 12px;
  cursor: pointer; border-radius: 6px; font: inherit; }
.tabs button.on { background: #eff5f1; color: #0f3d3e; font-weight: 600; }
.num { margin-left: 6px; font-size: 11px; color: #b4451f; font-variant-numeric: tabular-nums; }
.tip { font-size: 12px; color: #1f6d4a; margin: 8px 0; }
.tip.bad { color: #b4451f; }
.post { margin-bottom: 12px; }
.post-head { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.badge { background: #fbf1ec; color: #b4451f; border-radius: 4px; font-size: 11px; padding: 2px 8px; }
.state { font-size: 11px; border-radius: 4px; padding: 2px 8px; background: #f1f3f2; color: #55606b; }
.state.pending { background: #fff7e6; color: #a86a00; }
.state.approved { background: #eaf5ee; color: #1f6d4a; }
.state.rejected { background: #fbeeee; color: #b4451f; }
.meta { font-size: 12px; color: #8a938d; }
.post h2 { font-size: 17px; margin: 10px 0 6px; color: #0f172a; }
.text { margin: 0; color: #3a4650; line-height: 1.75; font-size: 14px; white-space: pre-wrap; }
.audit { font-size: 12px; color: #55606b; margin: 10px 0 0; }
.actions { display: flex; gap: 8px; margin-top: 12px; align-items: center; }
.note { flex: 1; margin-top: 0; }
.ok, .no { border-radius: 6px; padding: 8px 16px; cursor: pointer; font: inherit; white-space: nowrap; }
.ok { border: 0; background: #0f3d3e; color: #fff; }
.no { border: 1px solid #e0c9bd; background: #fff; color: #b4451f; }
.ok:disabled, .no:disabled { opacity: .6; }
.empty { color: #8a938d; font-size: 13px; }
</style>
