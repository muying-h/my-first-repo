<template>
  <div style="max-width: 760px; margin: 0 auto;">
    <div class="page-head">
      <h1>录入个人背景</h1>
      <p>带 * 为必填项。提交后进入规则初筛，不会保存账号或联系方式。</p>
    </div>

    <div class="card">
      <div v-if="error" class="notice notice-error" style="margin-bottom: 16px;">
        <b>提交失败</b>{{ error }}
      </div>

      <div class="form-grid">
        <label class="field">
          <span class="label">本科院校 <em>*</em></span>
          <input v-model="form.undergraduate_school" maxlength="100" placeholder="如：某某大学" />
        </label>
        <label class="field">
          <span class="label">本科专业 <em>*</em></span>
          <input v-model="form.undergraduate_major" maxlength="100" placeholder="如：计算机科学与技术" />
        </label>
        <label class="field">
          <span class="label">成绩排名 <em>*</em></span>
          <input v-model="form.rank_percent" maxlength="20" placeholder="如前20% 或 5/120" />
          <span class="hint">支持“前X%”或“X/Y”两种写法。</span>
        </label>
        <label class="field">
          <span class="label">目标专业</span>
          <input v-model="form.target_major" maxlength="100" placeholder="如：计算机技术" />
        </label>
        <label class="field">
          <span class="label">意向地域</span>
          <input v-model="form.preferred_region" maxlength="100" placeholder="如：江苏 / 浙江" />
        </label>
        <label class="field">
          <span class="label">风险偏好</span>
          <select v-model="form.risk_preference">
            <option value="">不限</option>
            <option value="冲">冲</option>
            <option value="稳">稳</option>
            <option value="保">保</option>
          </select>
        </label>
      </div>

      <div class="row" style="justify-content: space-between; margin-top: 6px;">
        <span class="hint">页面只做即时提示，后端会再次校验排名格式。</span>
        <button class="btn btn-primary" :disabled="submitting" @click="submit">
          {{ submitting ? '生成中…' : '生成推荐清单' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import http, { errMsg } from '../api'

const router = useRouter()
const form = reactive({
  undergraduate_school: '',
  undergraduate_major: '',
  rank_percent: '',
  target_major: '',
  preferred_region: '',
  risk_preference: '',
})
const error = ref('')
const submitting = ref(false)

const submit = async () => {
  if (submitting.value) return
  error.value = ''
  if (!form.undergraduate_school.trim()) { error.value = '本科院校为必填项'; return }
  if (!form.undergraduate_major.trim()) { error.value = '本科专业为必填项'; return }
  if (!form.rank_percent.trim()) { error.value = '成绩排名为必填项'; return }
  if (!/^(前\d+%|\d+\/\d+)$/.test(form.rank_percent.trim())) {
    error.value = "成绩排名格式应为“前X%”或“X/Y”"
    return
  }
  submitting.value = true
  try {
    const { data } = await http.post('/profile', form)
    router.push('/result/' + data.profile_id)
  } catch (e) {
    error.value = errMsg(e, '提交失败，请确认后端服务已启动')
  } finally {
    submitting.value = false
  }
}
</script>
