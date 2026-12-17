<template>
  <div class="advisor-page">
    <button class="back" @click="goBack">← 返回推荐结果</button>
    <h2>评估报考把握</h2>
    <p class="lead">
      结合院校复试线、报录比与知识库资料，给出结论、依据、风险与下一步建议。
      AI 结论仅供参考，请以院校官网为准。
    </p>

    <div class="target">
      <div class="target-item">
        <span class="k">目标院校</span>
        <input v-if="!form.university" v-model="form.university" class="inline-input" placeholder="如：W大学" />
        <strong v-else>{{ form.university }}</strong>
      </div>
      <div class="target-item">
        <span class="k">目标专业</span>
        <input v-if="!form.major" v-model="form.major" class="inline-input" placeholder="如：计算机技术" />
        <strong v-else>{{ form.major }}</strong>
      </div>
      <div v-if="scoreLine" class="target-item">
        <span class="k">最新复试线</span><strong>{{ scoreLine }} 分</strong>
      </div>
    </div>

    <div class="card">
      <label class="field">
        <span class="label">初试预估分 <em>*</em></span>
        <input type="number" min="100" max="500" step="1" v-model="form.score"
               placeholder="例如 330" @keyup.enter="submit" />
        <span class="hint">只能填写 100–500 的整数；前端提示之外，后端会再次校验。</span>
      </label>
      <label class="field">
        <span class="label">本科背景</span>
        <input v-model="form.background" maxlength="200"
               placeholder="如：双非计算机，专业排名前20%" />
      </label>
      <label class="field">
        <span class="label">意向地区</span>
        <input v-model="form.region" maxlength="50" placeholder="如：浙江" />
      </label>

      <div v-if="error" class="alert error">
        <div class="alert-title">{{ error }}</div>
        <ul v-if="fieldErrors.length">
          <li v-for="(msg, i) in fieldErrors" :key="i">{{ msg }}</li>
        </ul>
      </div>

      <button class="primary" :disabled="submitting" @click="submit">
        {{ submitting ? '提交中…' : '开始评估' }}
      </button>
      <p class="hint center">
        提交后会生成独立任务编号；处理期间可离开或刷新页面，任务状态不会丢失。
      </p>
    </div>

    <div class="trust">
      <strong>说明：</strong>AI 只依据样例库与检索资料作答，资料不足时会明确拒答；
      模型输出会经过程序校验，未通过时回退为规则结论并标注。
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http, { errMsg } from '../api'

const route = useRoute()
const router = useRouter()

const form = reactive({
  university: String(route.query.university || ''),
  major: String(route.query.major || ''),
  score: route.query.score ? String(route.query.score) : '',
  background: '',
  region: '',
})
const scoreLine = computed(() => route.query.scoreLine || '')
const submitting = ref(false)
const error = ref('')
const fieldErrors = ref([])
const token = ref(newToken())

function newToken() {
  if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID()
  return 'tok-' + Date.now() + '-' + Math.random().toString(16).slice(2)
}

const labelMap = { university: '目标院校', major: '目标专业', score: '初试预估分',
  background: '本科背景', region: '意向地区', client_token: '提交令牌' }

const goBack = () => {
  const id = route.query.profileId
  if (id) router.push('/result/' + id)
  else router.push('/universities')
}

const applyProfile = async () => {
  const id = route.query.profileId
  if (!id) return
  try {
    const { data } = await http.get(`/profile/${id}`)
    const parts = []
    if (data.undergraduate_school) parts.push(data.undergraduate_school)
    if (data.undergraduate_major) parts.push(data.undergraduate_major)
    if (data.rank_percent) parts.push('排名' + data.rank_percent)
    form.background = parts.join('，').slice(0, 200)
    form.region = data.preferred_region || ''
  } catch (e) {
    // 背景信息只用于预填，读取失败不阻断评估
  }
}

const submit = async () => {
  if (submitting.value) return
  error.value = ''
  fieldErrors.value = []
  if (!form.university.trim()) { error.value = '请填写目标院校'; return }
  if (!form.major.trim()) { error.value = '请填写目标专业'; return }
  const score = Number(form.score)
  if (!form.score || !Number.isInteger(score) || score < 100 || score > 500) {
    error.value = '初试预估分必须是 100–500 的整数'
    return
  }
  submitting.value = true
  try {
    const payload = {
      university: form.university.trim(),
      major: form.major.trim(),
      score,
      background: form.background.trim(),
      region: form.region.trim(),
      client_token: token.value,
    }
    if (route.query.simulate) payload.simulate = String(route.query.simulate)
    const { data } = await http.post('/advisor/tasks', payload)
    token.value = newToken()
    router.replace({ path: '/advisor/task/' + data.task_no })
  } catch (e) {
    const body = e.response && e.response.data
    if (body && body.fields) {
      error.value = body.message || '输入不合法，请检查后重试'
      const items = []
      Object.keys(body.fields).forEach((k) => {
        const name = labelMap[k] || k
        body.fields[k].forEach((msg) => items.push(`${name}：${msg}`))
      })
      fieldErrors.value = items
    } else if (body && body.message) {
      error.value = body.message
    } else {
      error.value = errMsg(e, '提交失败：无法连接后端服务，请确认服务已启动后重试')
    }
  } finally {
    submitting.value = false
  }
}

onMounted(applyProfile)
</script>

<style scoped>
.advisor-page { max-width: 720px; margin: 30px auto 60px; padding: 0 20px; color: var(--ink); }
.back { border: none; background: none; color: var(--ink-3); cursor: pointer; padding: 0; font-size: 13px; font-family: inherit; letter-spacing: .02em; }
.back:hover { color: var(--primary); }
h2 { margin: 14px 0 6px; font-family: var(--serif); font-size: 25px; letter-spacing: .01em; }
.lead { color: var(--ink-2); line-height: 1.8; margin: 0 0 20px; font-size: 13.5px; }
.target { display: flex; flex-wrap: wrap; gap: 0; margin-bottom: 16px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); }
.target-item { flex: 1 1 170px; padding: 11px 16px; border-right: 1px solid var(--line); }
.target-item:last-child { border-right: none; }
.target-item .k { display: block; font-size: 11.5px; color: var(--ink-3); letter-spacing: .04em; margin-bottom: 3px; }
.target-item strong { font-size: 16px; }
.inline-input { border: 1px solid var(--line-strong); border-radius: 4px; padding: 3px 8px; width: 92%; font-size: 14px; font-family: inherit; }
.inline-input:focus { outline: none; border-color: var(--primary-2); box-shadow: 0 0 0 3px rgba(15,61,62,.1); }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); padding: 22px; box-shadow: var(--shadow); }
.field { display: block; margin-bottom: 18px; }
.label { display: block; font-size: 12.5px; font-weight: 600; letter-spacing: .03em; color: var(--ink-2); margin-bottom: 7px; }
.label em { color: var(--accent); font-style: normal; }
.field input { width: 100%; box-sizing: border-box; border: 1px solid var(--line-strong); border-radius: var(--radius); padding: 9px 12px; font-size: 14.5px; font-family: inherit; color: var(--ink); }
.field input:focus { outline: none; border-color: var(--primary-2); box-shadow: 0 0 0 3px rgba(15,61,62,.1); }
.hint { display: block; color: var(--ink-3); font-size: 12px; margin-top: 6px; line-height: 1.7; }
.hint.center { text-align: center; }
.primary { width: 100%; border: 1px solid var(--primary); border-radius: var(--radius); background: var(--primary); color: #fff; font-size: 14.5px; padding: 11px; cursor: pointer; font-family: inherit; letter-spacing: .02em; }
.primary:hover { background: var(--primary-2); border-color: var(--primary-2); }
.primary:disabled { opacity: .6; cursor: not-allowed; }
.alert { border-radius: var(--radius); padding: 11px 14px; font-size: 13px; margin-bottom: 16px; line-height: 1.7; }
.alert.error { background: #fdf5f4; border: 1px solid #f2d8d4; border-left: 3px solid var(--danger); color: #8a2318; }
.alert-title { font-weight: 600; }
.alert ul { margin: 6px 0 0; padding-left: 20px; }
.trust { margin-top: 16px; font-size: 12.5px; color: var(--ink-3); line-height: 1.8; background: var(--surface-2); border: 1px solid var(--line); border-left: 3px solid var(--line-strong); border-radius: var(--radius); padding: 12px 16px; }
.trust strong { color: var(--ink-2); }
</style>
