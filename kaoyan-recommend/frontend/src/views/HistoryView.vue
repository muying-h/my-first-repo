<template>
  <div style="max-width: 860px; margin: 0 auto;">
    <div class="page-head spread">
      <div>
        <h1>我的评估记录</h1>
        <p>记录保存在本机后端，按当前浏览器标识区分；可随时删除，不影响其他访客。</p>
      </div>
      <div class="row">
        <button class="btn btn-ghost btn-sm" :disabled="loading" @click="load">刷新</button>
        <button class="btn btn-danger btn-sm" :disabled="loading || items.length === 0" @click="clearAll">
          清空记录
        </button>
      </div>
    </div>

    <div v-if="loading" class="card">正在读取记录…</div>

    <div v-else-if="error" class="notice notice-error">
      <b>读取失败</b>{{ error }}
      <div style="margin-top: 8px;">
        <button class="btn btn-ghost btn-sm" @click="load">重试</button>
      </div>
    </div>

    <template v-else>
      <div v-if="items.length === 0" class="empty">
        <h3>还没有评估记录</h3>
        <p>完成一次 AI 报考把握评估后，任务会自动出现在这里，刷新页面也不会丢失。</p>
        <div class="row" style="justify-content: center; margin-top: 12px;">
          <router-link class="btn btn-primary" to="/universities">去院校库评估</router-link>
          <router-link class="btn btn-ghost" to="/profile">按背景推荐</router-link>
        </div>
      </div>

      <div v-else>
        <p class="hint" style="margin: 0 0 10px;">共 {{ total }} 条，显示最近 {{ items.length }} 条。</p>
        <div
          v-for="it in items"
          :key="it.task_no"
          class="history-item"
          @click="open(it)"
        >
          <div class="history-main">
            <h3>{{ it.university }} · {{ it.major }}</h3>
            <p>
              初试预估 {{ it.score }} 分 · 创建于 {{ formatTime(it.created_at) }}
              · 任务号 {{ it.task_no }}
            </p>
            <p v-if="it.summary" style="margin-top: 6px; color: #475467;">
              {{ it.summary }}
            </p>
            <div class="row" style="margin-top: 8px;">
              <span v-if="it.verdict" class="tag" :class="verdictClass(it.verdict)">
                {{ it.verdict }}
              </span>
              <span v-if="it.degraded" class="tag tag-warn">规则降级</span>
              <span v-if="it.edited" class="tag tag-brand">人工修改稿</span>
              <span v-if="it.handoff" class="tag tag-warn">已转人工</span>
              <span v-if="it.abandoned" class="tag tag-muted">已放弃</span>
            </div>
          </div>
          <div class="history-side">
            <span class="tag" :class="statusClass(it.status)">{{ it.status_text }}</span>
            <button class="btn btn-danger btn-sm" @click.stop="remove(it)">删除</button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import http, { errMsg, formatTime } from '../api'

const router = useRouter()
const items = ref([])
const total = ref(0)
const loading = ref(true)
const error = ref('')

const statusClass = (s) => ({
  waiting: 'tag-muted',
  processing: 'tag-brand',
  success: 'tag-ok',
  failed: 'tag-danger',
  cancelled: 'tag-muted',
}[s] || 'tag')

const verdictClass = (v) => ({
  保底: 'tag-ok',
  稳妥: 'tag-brand',
  冲刺: 'tag-warn',
  不建议: 'tag-danger',
}[v] || 'tag')

const load = async () => {
  loading.value = true
  error.value = ''
  try {
    const { data } = await http.get('/advisor/tasks', { params: { limit: 50 } })
    items.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    error.value = errMsg(e, '请确认后端服务已启动')
  } finally {
    loading.value = false
  }
}

const open = (it) => router.push('/advisor/task/' + it.task_no)

const remove = async (it) => {
  if (!window.confirm(`删除“${it.university} · ${it.major}”这条评估记录？删除后无法恢复。`)) return
  try {
    await http.delete('/advisor/tasks/' + it.task_no)
    await load()
  } catch (e) {
    window.alert(errMsg(e, '删除失败，请稍后重试'))
  }
}

const clearAll = async () => {
  if (!window.confirm('清空当前浏览器标识下的全部评估记录？该操作不可恢复。')) return
  try {
    await http.delete('/advisor/tasks')
    await load()
  } catch (e) {
    window.alert(errMsg(e, '清空失败，请稍后重试'))
  }
}

onMounted(load)
</script>
