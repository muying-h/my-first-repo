// 实验12/14：投稿式经验库与论坛（仅展示，不参与判定）
import http from './api'

export function submitContribPost(payload) {
  return http.post('/contrib/posts', payload).then((r) => r.data)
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
