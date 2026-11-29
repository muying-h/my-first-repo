<template>
  <div style="max-width: 860px; margin: 0 auto;">
    <div class="page-head spread">
      <div>
        <h1>推荐结果</h1>
        <p v-if="!loading && !error">规则初筛候选共 {{ candidates.length }} 条，按匹配分从高到低排列。</p>
        <p v-else>正在根据你的背景生成候选清单…</p>
      </div>
      <div class="row">
        <router-link class="btn btn-ghost btn-sm" to="/profile">重新填写</router-link>
        <router-link class="btn btn-ghost btn-sm" to="/universities">院校库</router-link>
      </div>
    </div>

    <div v-if="loading" class="card">加载中…</div>

    <div v-else-if="error" class="notice notice-error">
      <b>获取推荐失败</b>{{ error }}
    </div>

    <template v-else>
      <div v-if="notice" class="notice notice-info">{{ notice }}</div>

      <div v-if="candidates.length === 0" class="empty">
        <h3>暂未命中候选院校</h3>
        <p>可以放宽地域或专业条件后重试，或先到院校库浏览样例数据。</p>
        <router-link class="btn btn-primary" to="/profile">重新填写背景</router-link>
      </div>

      <div v-for="(c, i) in candidates" :key="i" class="candidate">
        <div class="spread">
          <h3>{{ c.university }} · {{ c.major }}</h3>
          <span class="tag tag-brand">第 {{ i + 1 }} 位</span>
        </div>
        <div class="facts">
          <span class="tag">{{ c.year }} 复试线 {{ c.score_line }} 分</span>
          <span class="tag">报录比 {{ c.ratio }}</span>
          <span v-if="c.enrollment" class="tag">招生 {{ c.enrollment }} 人</span>
          <span v-if="c.pending" class="tag tag-warn">数据待核实</span>
        </div>
        <p class="reason"><b>匹配理由：</b>{{ c.reason }}</p>
        <p v-if="c.risk" class="risk"><b>风险提示：</b>{{ c.risk }}</p>
        <p v-if="c.pending" class="hint">△ 部分数据缺失，请以院校官网公布为准。</p>
        <div class="foot">
          <span class="hint">想进一步判断录取把握？可以针对这一条发起 AI 评估。</span>
          <button class="btn btn-primary btn-sm" @click="assess(c)">评估报考把握</button>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http, { errMsg } from '../api'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const error = ref('')
const notice = ref('')
const candidates = ref([])

const assess = (c) => {
  router.push({
    path: '/advisor',
    query: {
      university: c.university,
      major: c.major,
      scoreLine: c.score_line,
      profileId: route.params.profileId,
    },
  })
}

onMounted(async () => {
  try {
    const { data } = await http.post('/recommend', { profile_id: route.params.profileId })
    notice.value = data.notice || ''
    candidates.value = data.candidates || []
  } catch (e) {
    error.value = errMsg(e, '获取推荐失败，请稍后重试')
  } finally {
    loading.value = false
  }
})
</script>
