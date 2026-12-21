<template>
  <section class="feedback">
    <header class="head">
      <div>
        <p class="eyebrow">意见台 · 只收集建议，不参与判定</p>
        <h1>告诉我们哪里不好用</h1>
        <p class="sub">建议匿名提交，管理员在审核台标记已阅 / 已采纳 / 不采纳；获币榜作者的建议会优先展示，便于后期迭代。</p>
      </div>
    </header>

    <form class="card form" @submit.prevent="submit">
      <div class="row">
        <label>建议分类
          <select v-model="form.category">
            <option value="feature">功能建议</option>
            <option value="content">内容治理</option>
            <option value="ux">体验问题</option>
            <option value="other">其他</option>
          </select>
        </label>
        <label>昵称（可选）
          <input v-model="form.nickname" maxlength="30"
            placeholder="与获币榜相同的昵称会标为优先建议" />
        </label>
      </div>
      <label class="full">建议内容
        <textarea v-model="form.content" rows="5" maxlength="1000"
          placeholder="请写清楚你遇到的问题或希望增加的功能；手机号、邮箱会自动脱敏"></textarea>
      </label>
      <p class="hint">仅昵称匹配，未实名核验；请勿填写手机号、身份证号等个人信息。</p>
      <p v-if="tip" class="tip" :class="{ bad: tipBad }">{{ tip }}</p>
      <button class="primary" :disabled="sending">{{ sending ? '提交中…' : '提交建议' }}</button>
    </form>

    <div class="card adopted">
      <h2>已采纳建议</h2>
      <p class="hint">管理员标记为“已采纳”的建议会展示在这里（不展示昵称）。</p>
      <article v-for="a in adopted" :key="a.id" class="item">
        <div class="item-head">
          <span class="badge">{{ a.category_label }}</span>
          <span class="meta">{{ a.handled_at || '' }}</span>
        </div>
        <p class="text">{{ a.content }}</p>
        <p v-if="a.admin_note" class="reply">平台回复：{{ a.admin_note }}</p>
      </article>
      <p v-if="!adopted.length" class="hint">还没有已采纳的建议。</p>
    </div>
  </section>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { fetchAdoptedFeedback, submitFeedback } from '../contrib'
import { errMsg } from '../api'

const form = reactive({ category: 'feature', nickname: '', content: '' })
const sending = ref(false)
const tip = ref('')
const tipBad = ref(false)
const adopted = ref([])

async function loadAdopted() {
  try {
    const r = await fetchAdoptedFeedback()
    adopted.value = r.results || []
  } catch (e) { /* 列表失败不影响提交 */ }
}

async function submit() {
  tip.value = ''
  const content = form.content.trim()
  if (!content) {
    tip.value = '请填写建议内容'
    tipBad.value = true
    return
  }
  sending.value = true
  try {
    const r = await submitFeedback({ ...form, content })
    tip.value = r.message
    tipBad.value = false
    form.content = ''
    await loadAdopted()
  } catch (e) {
    tip.value = errMsg(e, '提交失败，请稍后再试')
    tipBad.value = true
  } finally {
    sending.value = false
  }
}

onMounted(loadAdopted)
</script>

<style scoped>
.feedback { max-width: 900px; margin: 0 auto; padding: 32px 20px 60px; }
.head { margin-bottom: 16px; }
.eyebrow { color: #b4451f; font-size: 12px; letter-spacing: 2px; margin: 0 0 6px; }
h1 { margin: 0 0 6px; font-size: 26px; color: #0f172a; }
.sub { color: #55606b; margin: 0; font-size: 13px; line-height: 1.7; }
.card { background: #fff; border: 1px solid #e3e8e6; border-radius: 6px; padding: 18px; }
.form { margin-bottom: 16px; }
.row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
label { display: block; font-size: 12px; color: #55606b; }
label.full { margin-top: 12px; }
input, select, textarea { width: 100%; box-sizing: border-box; margin-top: 6px;
  border: 1px solid #d8ded9; border-radius: 6px; padding: 9px 10px; font: inherit; }
textarea { resize: vertical; }
.hint { font-size: 11px; color: #8a938d; margin: 8px 0 0; line-height: 1.6; }
.tip { font-size: 12px; color: #1f6d4a; margin: 8px 0 0; }
.tip.bad { color: #b4451f; }
.primary { margin-top: 12px; background: #0f3d3e; color: #fff; border: 0;
  border-radius: 6px; padding: 10px 20px; cursor: pointer; }
.primary:disabled { opacity: .6; cursor: default; }
.adopted h2 { margin: 0 0 6px; font-size: 16px; color: #0f3d3e; }
.item { padding: 12px 0; border-top: 1px solid #eef2ef; }
.item-head { display: flex; align-items: center; gap: 8px; }
.badge { background: #fbf1ec; color: #b4451f; border-radius: 4px; font-size: 11px; padding: 2px 8px; }
.meta { font-size: 11px; color: #8a938d; }
.text { margin: 8px 0 0; font-size: 13px; color: #3a4650; line-height: 1.75; white-space: pre-wrap; }
.reply { margin: 6px 0 0; font-size: 12px; color: #1f6d4a; }
@media (max-width: 700px) { .row { grid-template-columns: 1fr; } }
</style>
