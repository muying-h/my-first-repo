// 实验12：投稿式经验库（仅展示，不参与判定）
export function submitContribPost(payload) {
  return http.post('/contrib/posts', payload).then((r) => r.data)
}

export function fetchContribPosts(params = {}) {
  return http.get('/contrib/posts', { params }).then((r) => r.data)
}
