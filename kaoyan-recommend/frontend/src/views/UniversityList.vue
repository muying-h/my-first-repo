<template>
  <div>
    <div class="page-head spread">
      <div>
        <h1>院校库</h1>
        <p>共 {{ list.length }} 所示例院校。选择专业可直接发起 AI 报考把握评估。</p>
      </div>
      <router-link class="btn btn-ghost btn-sm" to="/profile">按背景推荐</router-link>
    </div>

    <div v-if="loading" class="card">加载中…</div>

    <div v-else-if="error" class="notice notice-error">
      <b>院校数据加载失败</b>{{ error }}
    </div>

    <template v-else>
      <div class="filters">
        <select v-model="level">
          <option value="">全部层次</option>
          <option v-for="l in levels" :key="l" :value="l">{{ l }}</option>
        </select>
        <select v-model="region">
          <option value="">全部地域</option>
          <option v-for="r in regions" :key="r" :value="r">{{ r }}</option>
        </select>
        <span class="tag tag-warn">演示数据，非真实招生信息</span>
      </div>

      <div v-if="filtered.length === 0" class="empty">
        <h3>暂无院校数据</h3>
        <p>
          先在后端执行 <code>python manage.py load_sample_data</code> 导入示例院校，
          或调整上方筛选条件。
        </p>
      </div>

      <div v-for="u in filtered" :key="u.university_id" class="uni-card">
        <h3>
          {{ u.name }}
          <span class="tag tag-brand">{{ u.level }}</span>
          <span class="tag">{{ u.region }}</span>
          <span v-if="u.self_line" class="tag tag-warn">自主划线</span>
        </h3>
        <p v-if="u.website" class="hint" style="margin: 6px 0 0;">
          官网：<a :href="u.website" target="_blank" rel="noopener">{{ u.website }}</a>
        </p>

        <div v-for="m in u.majors" :key="m.major_id" class="major">
          <div class="major-head">
            <div>
              <b>{{ m.name }}</b>
              <span class="tag" style="margin-left: 6px;">{{ m.degree_type }}</span>
              <p v-if="m.exam_subjects" class="hint" style="margin: 4px 0 0;">
                初试科目：{{ m.exam_subjects }}
              </p>
            </div>
            <button class="btn btn-primary btn-sm" @click="assess(u, m)">评估报考把握</button>
          </div>

          <div v-if="sortedAdmissions(m).length" class="admissions">
            <span v-for="a in sortedAdmissions(m)" :key="a.admission_id" class="adm">
              {{ a.year }} 年：<b>{{ a.score_line }} 分</b>
              · 报录比 {{ a.ratio || '待核实' }}
              <template v-if="a.enrollment"> · 招 {{ a.enrollment }} 人</template>
              <span v-if="a.pending" title="数据待核实">△</span>
            </span>
          </div>
          <p v-else class="hint">暂无招生数据。</p>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import http, { errMsg } from '../api'

const router = useRouter()
const list = ref([])
const loading = ref(true)
const error = ref('')
const level = ref('')
const region = ref('')

const levels = computed(() => [...new Set(list.value.map((u) => u.level))].filter(Boolean))
const regions = computed(() => [...new Set(list.value.map((u) => u.region))].filter(Boolean))

const filtered = computed(() =>
  list.value.filter((u) => (!level.value || u.level === level.value)
    && (!region.value || u.region === region.value)))

const sortedAdmissions = (m) =>
  [...(m.admissions || [])].sort((a, b) => b.year - a.year)

const assess = (u, m) => {
  const latest = sortedAdmissions(m)[0]
  router.push({
    path: '/advisor',
    query: {
      university: u.name,
      major: m.name,
      scoreLine: latest ? latest.score_line : '',
    },
  })
}

onMounted(async () => {
  try {
    const { data } = await http.get('/universities/')
    list.value = Array.isArray(data) ? data : []
  } catch (e) {
    error.value = errMsg(e, '请确认后端服务已启动')
  } finally {
    loading.value = false
  }
})
</script>
