// 实验12/14：投稿式经验库与论坛（仅展示，不参与判定）
import http from './api'

export function submitContribPost(payload) {
  // 若当前浏览器登录了审核员账号，带上 Token，让后端拒绝“审核员投稿”
  const t = getAdminToken()
  const headers = t ? { Authorization: `Token ${t}` } : {}
  return http.post('/contrib/posts', payload, { headers }).then((r) => r.data)
}

export function fetchContribPosts(params = {}) {
  return http.get('/contrib/posts', { params }).then((r) => r.data)
}

// 投币：服务端按访客去重，每人每帖 1 币
export function coinPost(id) {
  return http.post(`/contrib/posts/${id}/coin`).then((r) => r.data)
}

export function fetchLeaderboard() {
  return http.get('/contrib/leaderboard').then((r) => r.data)
}

export function fetchMyCoins(nickname = '') {
  const params = nickname ? { nickname } : {}
  return http.get('/contrib/me/coins', { params }).then((r) => r.data)
}

// 同问：每人每帖 1 次，只聚合展示
export function sameQuestionPost(id) {
  return http.post(`/contrib/posts/${id}/same-question`).then((r) => r.data)
}

// 举报：每人每帖 1 次，进入审核台由管理员处置
export function reportPost(id, reason, detail = '') {
  return http.post(`/contrib/posts/${id}/report`, { reason, detail }).then((r) => r.data)
}

// ---- 审核台：管理员登录（Token 认证）与审核 ----
const TOKEN_KEY = 'kyd:admin_token'

export function getAdminToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setAdminToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

function authHeaders() {
  const t = getAdminToken()
  return t ? { Authorization: `Token ${t}` } : {}
}

export function adminLogin(username, password) {
  return http.post('/contrib/admin/login', { username, password }).then((r) => r.data)
}

export function adminLogout() {
  return http.post('/contrib/admin/logout', {}, { headers: authHeaders() }).then((r) => r.data)
}

export function fetchAdminPosts(status = 'pending') {
  return http.get('/contrib/admin/posts', { params: { status }, headers: authHeaders() }).then((r) => r.data)
}

export function reviewPost(id, action, note = '') {
  return http.post(`/contrib/admin/posts/${id}/review`, { action, note }, { headers: authHeaders() }).then((r) => r.data)
}

// ---- 意见台：匿名提交建议；获币榜作者昵称匹配会标优先（未实名核验） ----
export function submitFeedback(payload) {
  return http.post('/contrib/feedback', payload).then((r) => r.data)
}

export function fetchAdoptedFeedback() {
  return http.get('/contrib/feedback').then((r) => r.data)
}

export function fetchAdminFeedback(status = '') {
  const params = status ? { status } : {}
  return http.get('/contrib/admin/feedback', { params, headers: authHeaders() }).then((r) => r.data)
}

export function handleFeedback(id, status, note = '') {
  return http.post(`/contrib/admin/feedback/${id}/handle`, { status, note }, { headers: authHeaders() }).then((r) => r.data)
}
