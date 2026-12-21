import http from './api'

export function fetchPrograms() {
  return http.get('/planning/programs').then((r) => r.data)
}

export function checkEligibility(payload) {
  return http.post('/planning/eligibility', payload).then((r) => r.data)
}

export function fetchQuota(params) {
  return http.get('/planning/quota', { params }).then((r) => r.data)
}

export function fetchCost(params) {
  return http.get('/planning/cost', { params }).then((r) => r.data)
}

export function fetchOutcomes(params) {
  return http.get('/planning/outcomes', { params }).then((r) => r.data)
}

export function fetchChanges(params) {
  return http.get('/planning/changes', { params }).then((r) => r.data)
}
