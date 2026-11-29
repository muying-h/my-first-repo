import axios from 'axios'

const VISITOR_KEY = 'kaoyan.visitor.v1'

function makeVisitorId() {
  if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID()
  return 'v-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10)
}

function readVisitorId() {
  try {
    const saved = localStorage.getItem(VISITOR_KEY)
    if (saved) return saved
    const created = makeVisitorId()
    localStorage.setItem(VISITOR_KEY, created)
    return created
  } catch (e) {
    // 隐私模式等无法写 localStorage 时，仅本次会话有效
    return makeVisitorId()
  }
}

// 匿名访客标识：只用于“我的记录”归属，不含任何身份信息
export const visitorId = readVisitorId()

// 开发时由 Vite 代理 /api 到 127.0.0.1:8000；
// 部署到其他地址时通过 VITE_API_BASE 指定完整前缀
const http = axios.create({
  baseURL: import.meta.env.VITE_API_BASE || '/api',
  timeout: 20000,
  headers: { 'X-Visitor-Id': visitorId },
})

export function errMsg(e, fallback = '操作失败，请稍后重试') {
  const body = e && e.response && e.response.data
  if (body && typeof body === 'object') {
    if (body.message) return body.message
    if (body.detail) return body.detail
  }
  if (e && e.code === 'ECONNABORTED') return '请求超时，请稍后重试'
  return fallback
}

export function formatTime(value) {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleString('zh-CN', { hour12: false })
}

export default http
