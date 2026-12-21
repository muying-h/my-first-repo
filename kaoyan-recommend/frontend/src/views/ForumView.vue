<template>
  <section class="forum">
    <header class="head">
      <div>
        <p class="eyebrow">社区 · 只展示，不参与判定</p>
        <h1>上岸经验与复试内容</h1>
        <p class="sub">署名投稿、人工审核；这里的每一个数字都不会进入评估结论。</p>
      </div>
      <button class="ghost" @click="formOpen = !formOpen">
        {{ formOpen ? '收起投稿' : '我要投稿' }}
      </button>
    </header>

    <form v-if="formOpen" class="card form" @submit.prevent="submit">
      <div class="grid">
        <label>院校<input v-model="form.university" placeholder="如 W大学" maxlength="100" /></label>
        <label>专业<input v-model="form.major" placeholder="如 计算机技术" maxlength="100" /></label>
        <label>分类
          <select v-model="form.category">
            <option value="experience">上岸经验</option>
            <option value="interview">复试内容</option>
            <option value="material">资料共享</option>
          </select>
        </label>
        <label>昵称<input v-model="form.nickname" placeholder="可不填" maxlength="30" /></label>
      </div>
      <label class="full">标题<input v-model="form.title" maxlength="80" placeholder="一句话说清这条经验" /></label>
      <label class="full">正文<textarea v-model="form.body" rows="5" maxlength="2000"
        placeholder="只写准备方式与复试流程；手机号邮箱会自动脱敏"></textarea></label>
      <p class="hint">本平台面向 18 周岁以上用户；请勿填写手机号、身份证号等个人信息，手机号与邮箱会自动脱敏。投稿只展示经验，不进入评估。</p>
      <p v-if="tip" class="tip" :class="{ bad: tipBad }">{{ tip }}</p>
      <button class="primary" :disabled="sending">{{ sending ? '提交中…' : '提交（待审核）' }}</button>
    </form>

    <div class="body">
      <main>
        <div class="search-row">
          <input v-model="keyword" class="search" maxlength="50"
            placeholder="搜索学校 / 专业 / 关键词，如：W大学 复试" @input="onSearchInput" @keyup.enter="load" />
          <button v-if="keyword" class="clear" @click="clearSearch">清除</button>
        </div>
        <div class="toolbar">
          <div class="tabs">
            <button v-for="t in tabs" :key="t.value"
              :class="{ on: category === t.value }" @click="setCategory(t.value)">{{ t.label }}</button>
          </div>
          <select v-model="sort" @change="load">
            <option value="new">最新</option>
            <option value="hot">获币最多</option>
            <option value="asked">同问最多</option>
          </select>
        </div>
        <p v-if="keyword && !error" class="hint found">“{{ keyword }}” 找到 {{ total }} 条</p>

        <p v-if="error" class="tip bad">{{ error }}</p>
        <p v-if="tip" class="tip" :class="{ bad: tipBad }">{{ tip }}</p>
        <article v-for="p in posts" :key="p.id" class="card post">
          <div class="post-head">
            <span class="badge">{{ p.category_label }}</span>
            <span class="meta">{{ p.nickname }} · {{ p.university }} {{ p.major }} · {{ p.created_at }}</span>
          </div>
          <h2>{{ p.title }}</h2>
          <p class="text">{{ p.body }}</p>
          <div class="foot">
            <span class="src">来源：{{ p.source_level || '用户投稿' }}（未经核验）· 未参与判定</span>
            <div class="acts">
              <button class="ask" :class="{ done: asked[p.id] }" @click="giveAsk(p)">
                <span class="dot"></span>{{ asked[p.id] ? '已同问' : '同问' }} {{ p.asks }}
              </button>
              <button class="coin" :class="{ done: voted[p.id] }" @click="giveCoin(p)">
                <span class="dot"></span>{{ voted[p.id] ? '已投币' : '投币' }} {{ p.coins }}
              </button>
              <button class="report-link" @click="openReport(p)">举报</button>
            </div>
          </div>
          <form v-if="reportId === p.id" class="report-form" @submit.prevent="sendReport(p)">
            <select v-model="reportForm.reason">
              <option value="spam">广告/引流</option>
              <option value="abuse">攻击/辱骂</option>
              <option value="privacy">泄露隐私</option>
              <option value="false">虚假信息</option>
              <option value="other">其他</option>
            </select>
            <input v-model="reportForm.detail" maxlength="200" placeholder="补充说明（可不填，手机号等会自动脱敏）" />
            <button class="no" type="submit" :disabled="reportBusy">{{ reportBusy ? '提交中…' : '提交举报' }}</button>
            <button class="plain" type="button" @click="reportId = null">取消</button>
          </form>
        </article>
        <p v-if="!posts.length && !error" class="empty">
          {{ keyword || category ? '没有找到匹配的投稿。' : '还没有通过审核的投稿。' }}
          <button v-if="keyword || category" class="link" @click="resetFilters">查看全部</button>
        </p>
      </main>

      <aside class="card side">
        <h3>获币榜</h3>
        <p class="hint">币只表示“这条经验有用”，不可兑换，也不带来任何特权。</p>
        <ol>
          <li v-for="(u, i) in board" :key="u.nickname">
            <span class="rank">{{ i + 1 }}</span>
            <span class="nick">{{ u.nickname }}</span>
            <span class="val">{{ u.coins }} 币 · {{ u.posts }} 篇</span>
          </li>
        </ol>
        <p v-if="!board.length" class="hint">还没有人获得投币。</p>

        <div class="me">
          <h3>我的研币</h3>
          <p class="hint">无账号体系：投出按本机统计，收到按投稿昵称统计。</p>
          <label class="me-nick">我的投稿昵称
            <input v-model="myNick" maxlength="30" placeholder="填投稿时用的昵称"
              @keyup.enter="saveMyNick" />
          </label>
          <button class="ghost small" @click="saveMyNick">查看我的研币</button>
          <div class="me-stats">
            <div><b>{{ me.given }}</b><span>我投出的币</span></div>
            <div><b>{{ me.received }}</b><span>我收到的币</span></div>
          </div>
          <p v-if="me.top_rank" class="hint">当前获币榜第 {{ me.top_rank }} 名 · {{ me.posts }} 篇过审投稿</p>
          <p v-else-if="myNick" class="hint">{{ me.posts }} 篇过审投稿</p>
        </div>
      </aside>
    </div>
  </section>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { coinPost, fetchContribPosts, fetchLeaderboard, fetchMyCoins, reportPost, sameQuestionPost, submitContribPost } from '../contrib'
import { errMsg } from '../api'

const tabs = [
  { value: '', label: '全部' },
  { value: 'experience', label: '上岸经验' },
  { value: 'interview', label: '复试内容' },
  { value: 'material', label: '资料共享' },
]
const posts = ref([])
const board = ref([])
const total = ref(0)
const keyword = ref('')
const category = ref('')
const sort = ref('new')
const error = ref('')
const formOpen = ref(false)
const sending = ref(false)
const tip = ref('')
const tipBad = ref(false)
const voted = reactive({})
const asked = reactive({})
const myNick = ref('')
const me = reactive({ given: 0, received: 0, posts: 0, top_rank: null })
const reportId = ref(null)
const reportBusy = ref(false)
const reportForm = reactive({ reason: 'spam', detail: '' })
const form = reactive({
  university: '', major: '', category: 'experience', nickname: '', title: '', body: '',
})

function readVoted() {
  try {
    Object.assign(voted, JSON.parse(localStorage.getItem('kyd:coins') || '{}'))
  } catch (e) { /* 忽略损坏的本地记录 */ }
}

function markVoted(id) {
  voted[id] = true
  localStorage.setItem('kyd:coins', JSON.stringify(voted))
}

let searchTimer = null

function onSearchInput() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(load, 300)
}

function clearSearch() {
  keyword.value = ''
  load()
}

function resetFilters() {
  keyword.value = ''
  category.value = ''
  load()
}

async function loadBoard() {
  const b = await fetchLeaderboard()
  board.value = b.results || []
}

async function loadMe() {
  try {
    const r = await fetchMyCoins(myNick.value.trim())
    Object.assign(me, { given: r.given, received: r.received, posts: r.posts, top_rank: r.top_rank })
  } catch (e) { /* 统计失败不影响浏览 */ }
}

function saveMyNick() {
  myNick.value = myNick.value.trim()
  localStorage.setItem('kyd:nickname', myNick.value)
  loadMe()
}

async function load() {
  error.value = ''
  try {
    const params = { limit: 20, sort: sort.value }
    if (category.value) params.category = category.value
    if (keyword.value.trim()) params.q = keyword.value.trim()
    const r = await fetchContribPosts(params)
    posts.value = r.results || []
    total.value = r.total ?? posts.value.length
    // 服务端返回的已投/已同问状态为准，本地记录只做兜底
    for (const p of posts.value) {
      if (p.voted) markVoted(p.id)
      if (p.asked) asked[p.id] = true
    }
    await loadBoard()
    await loadMe()
  } catch (e) {
    error.value = errMsg(e, '加载失败，请确认后端已启动')
  }
}

function setCategory(v) {
  category.value = v
  load()
}

async function giveCoin(p) {
  if (voted[p.id]) return
  try {
    const r = await coinPost(p.id)
    p.coins = r.coins
    markVoted(p.id)
    tip.value = r.message
    tipBad.value = false
    await loadBoard()
  } catch (e) {
    tip.value = errMsg(e, '投币失败，请稍后再试')
    tipBad.value = true
  }
}

async function giveAsk(p) {
  if (asked[p.id]) return
  try {
    const r = await sameQuestionPost(p.id)
    p.asks = r.asks
    asked[p.id] = true
    tip.value = r.message
    tipBad.value = false
  } catch (e) {
    tip.value = errMsg(e, '同问失败，请稍后再试')
    tipBad.value = true
  }
}

function openReport(p) {
  reportId.value = p.id
  reportForm.reason = 'spam'
  reportForm.detail = ''
  tip.value = ''
}

async function sendReport(p) {
  reportBusy.value = true
  try {
    const r = await reportPost(p.id, reportForm.reason, reportForm.detail)
    tip.value = r.message
    tipBad.value = false
    reportId.value = null
  } catch (e) {
    tip.value = errMsg(e, '举报提交失败，请稍后再试')
    tipBad.value = true
  } finally {
    reportBusy.value = false
  }
}

async function submit() {
  tip.value = ''
  sending.value = true
  try {
    const r = await submitContribPost({ ...form })
    tip.value = r.message
    tipBad.value = false
    form.title = ''
    form.body = ''
    if (form.nickname.trim()) {
      myNick.value = form.nickname.trim()
      localStorage.setItem('kyd:nickname', myNick.value)
      await loadMe()
    }
  } catch (e) {
    tip.value = errMsg(e, '提交失败，请稍后再试')
    tipBad.value = true
  } finally {
    sending.value = false
  }
}

onMounted(() => {
  readVoted()
  myNick.value = localStorage.getItem('kyd:nickname') || ''
  load()
})
</script>

<style scoped>
.forum { max-width: 1080px; margin: 0 auto; padding: 32px 20px 60px; }
.head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; }
.eyebrow { color: #b4451f; font-size: 12px; letter-spacing: 2px; margin: 0 0 6px; }
h1 { margin: 0 0 6px; font-size: 28px; color: #0f172a; }
.sub { color: #55606b; margin: 0; font-size: 13px; }
.ghost { border: 1px solid #0f3d3e; color: #0f3d3e; background: #fff;
  border-radius: 6px; padding: 9px 16px; cursor: pointer; white-space: nowrap; }
.card { background: #fff; border: 1px solid #e3e8e6; border-radius: 6px; padding: 18px; }
.form { margin: 18px 0; }
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
label { display: block; font-size: 12px; color: #55606b; }
label.full { margin-top: 12px; }
input, select, textarea { width: 100%; box-sizing: border-box; margin-top: 6px;
  border: 1px solid #d8ded9; border-radius: 6px; padding: 9px 10px; font: inherit; }
textarea { resize: vertical; }
.primary { margin-top: 12px; background: #0f3d3e; color: #fff; border: 0;
  border-radius: 6px; padding: 10px 20px; cursor: pointer; }
.primary:disabled { opacity: .6; cursor: default; }
.tip { font-size: 12px; color: #1f6d4a; }
.tip.bad { color: #b4451f; }
.body { display: grid; grid-template-columns: 1fr 280px; gap: 18px; margin-top: 18px; }
.search-row { display: flex; gap: 8px; margin-bottom: 10px; }
.search { flex: 1; border: 1px solid #d8ded9; border-radius: 6px; padding: 9px 12px;
  font: inherit; background: #fff; }
.search:focus { outline: none; border-color: #0f3d3e; }
.clear { border: 1px solid #d8ded9; background: #fff; color: #55606b;
  border-radius: 6px; padding: 0 14px; cursor: pointer; }
.toolbar { display: flex; justify-content: space-between; margin-bottom: 12px; }
.hint.found { margin: -4px 0 10px; color: #0f3d3e; }
.link { border: 0; background: none; color: #0f3d3e; text-decoration: underline;
  cursor: pointer; padding: 0 4px; font: inherit; }
.tabs button { border: 0; background: none; color: #55606b; padding: 6px 10px;
  cursor: pointer; border-radius: 6px; }
.tabs button.on { background: #eff5f1; color: #0f3d3e; font-weight: 600; }
.post { margin-bottom: 12px; }
.post-head { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.badge { background: #fbf1ec; color: #b4451f; border-radius: 4px; font-size: 11px; padding: 2px 8px; }
.meta { font-size: 12px; color: #8a938d; }
.post h2 { font-size: 17px; margin: 10px 0 6px; color: #0f172a; }
.text { margin: 0; color: #3a4650; line-height: 1.75; font-size: 14px; }
.foot { display: flex; justify-content: space-between; align-items: center; margin-top: 12px; }
.src { font-size: 11px; color: #8a938d; }
.coin { border: 1px solid #e0c9bd; background: #fff; color: #b4451f; border-radius: 20px;
  padding: 5px 14px; cursor: pointer; font-variant-numeric: tabular-nums; }
.coin .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%;
  background: #b4451f; margin-right: 6px; }
.coin.done { border-color: #cfd6d1; color: #8a938d; background: #f6f7f6; }
.coin.done .dot { background: #b9c2bb; }
.acts { display: flex; gap: 8px; align-items: center; }
.ask { border: 1px solid #cfdcd6; background: #fff; color: #0f3d3e; border-radius: 20px;
  padding: 5px 14px; cursor: pointer; font-variant-numeric: tabular-nums; }
.ask .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%;
  background: #0f3d3e; margin-right: 6px; }
.ask.done { border-color: #cfd6d1; color: #8a938d; background: #f6f7f6; }
.ask.done .dot { background: #b9c2bb; }
.report-link { border: 0; background: none; color: #8a938d; font-size: 12px;
  cursor: pointer; text-decoration: underline; }
.report-form { display: flex; gap: 8px; align-items: center; margin-top: 10px;
  padding-top: 10px; border-top: 1px dashed #eceeed; }
.report-form select, .report-form input { margin-top: 0; }
.report-form select { width: 130px; flex: none; }
.report-form input { flex: 1; }
.no { border: 1px solid #e0c9bd; background: #fff; color: #b4451f; border-radius: 6px;
  padding: 8px 14px; cursor: pointer; white-space: nowrap; }
.no:disabled { opacity: .6; }
.plain { border: 0; background: none; color: #55606b; cursor: pointer; padding: 8px 6px; }
.side h3 { margin: 0 0 6px; font-size: 15px; color: #0f3d3e; }
.hint { font-size: 11px; color: #8a938d; margin: 0 0 10px; line-height: 1.6; }
.side ol { list-style: none; padding: 0; margin: 0; }
.me { margin-top: 18px; padding-top: 14px; border-top: 1px solid #eef2ef; }
.me h3 { margin: 0 0 6px; font-size: 15px; color: #0f3d3e; }
.me-nick { margin-top: 8px; }
.me .ghost.small { margin-top: 8px; padding: 6px 12px; font-size: 12px; }
.me-stats { display: flex; gap: 10px; margin-top: 12px; }
.me-stats div { flex: 1; background: #f6f8f7; border-radius: 6px; padding: 8px 10px; }
.me-stats b { display: block; font-size: 20px; color: #0f3d3e; font-variant-numeric: tabular-nums; }
.me-stats span { font-size: 11px; color: #8a938d; }
.side li { display: flex; align-items: baseline; gap: 8px; padding: 7px 0;
  border-top: 1px dashed #eceeed; font-size: 13px; }
.rank { width: 18px; color: #b4451f; font-variant-numeric: tabular-nums; }
.nick { flex: 1; color: #0f172a; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.val { color: #8a938d; font-size: 11px; }
.empty { color: #8a938d; font-size: 13px; }
@media (max-width: 860px) {
  .grid { grid-template-columns: repeat(2, 1fr); }
  .body { grid-template-columns: 1fr; }
}
</style>
