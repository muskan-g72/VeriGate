// VITE_API_URL is an origin only. Keep the API version in request paths so an
// accidentally supplied `/api/v1` suffix cannot create duplicated paths.
export const apiBaseUrl = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000')
  .replace(/\/api\/v1\/?$/, '')
  .replace(/\/$/, '')
const TOKEN_KEY = 'verigate_session'

export class ApiError extends Error {
  constructor(message, status = 0, code = 'request_failed', details = {}) {
    super(message); this.name = 'ApiError'; this.status = status; this.code = code; this.details = details
    Object.assign(this, details)
  }
}

export const sessionStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (token) => sessionStorage.setItem(TOKEN_KEY, token),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

async function request(path, options = {}) {
  const headers = new Headers(options.headers)
  const token = sessionStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const controller = new AbortController()
  const timeoutMs = options.timeout || 15000
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    const response = await fetch(`${apiBaseUrl}${path}`, {
      ...options,
      headers,
      signal: options.signal || controller.signal,
    })
    clearTimeout(timer)
    const payload = await response.json().catch(() => null)
    if (!response.ok) {
      const detail = payload?.detail
      const details = detail && typeof detail === 'object' ? detail : {}
      const message = typeof detail === 'string' ? detail : details.message || 'The request could not be completed.'
      const code = details.code || (response.status === 401 ? 'unauthorized' : 'request_failed')
      throw new ApiError(message, response.status, code, details)
    }
    return payload
  } catch (error) {
    clearTimeout(timer)
    if (error.name === 'AbortError') {
      throw new ApiError('Request timed out. Please check your connection and try again.', 408, 'timeout')
    }
    if (error instanceof ApiError) throw error
    throw new ApiError('VeriGate API is unavailable. Check the server and try again.', 0, 'unavailable')
  }
}

async function downloadBlob(path, fallbackFilename = 'verigate-proof-of-verification.pdf') {
  const headers = new Headers()
  const token = sessionStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  try {
    const response = await fetch(`${apiBaseUrl}${path}`, { headers })
    if (!response.ok) {
      const payload = typeof response.json === 'function' ? await response.json().catch(() => null) : null
      const detail = typeof payload?.detail === 'string' ? payload.detail : 'Failed to download file.'
      throw new ApiError(detail, response.status, response.status === 401 ? 'unauthorized' : 'request_failed')
    }
    const blob = await response.blob()
    const disposition = response.headers.get('Content-Disposition')
    let filename = fallbackFilename
    if (disposition && disposition.includes('filename=')) {
      const match = disposition.match(/filename="?([^"]+)"?/)
      if (match && match[1]) filename = match[1]
    }
    return { blob, filename }
  } catch (error) {
    if (error instanceof ApiError) throw error
    throw new ApiError('VeriGate API is unavailable. Check the server and try again.', 0, 'unavailable')
  }
}

export const authApi = {
  register: (data) => request('/api/v1/auth/register', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  login: (email, password) => request('/api/v1/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams({ username: email, password }) }),
  me: () => request('/api/v1/auth/me'),
  forgotPassword: (email) => request('/api/v1/auth/forgot-password', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email }) }),
  resetPassword: (token, password) => request('/api/v1/auth/reset-password', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token, password }) }),
  oauthLoginUrl: (provider) => `${apiBaseUrl}/api/v1/auth/${encodeURIComponent(provider)}/login`,
  exchangeOAuthCode: (code) => request('/api/v1/auth/oauth/exchange', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code }) }),
}

export const projectsApi = {
  list: () => request('/api/v1/projects'),
  read: (projectId) => request(`/api/v1/projects/${projectId}`),
  create: (data) => request('/api/v1/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  }),
  update: (projectId, data) => request(`/api/v1/projects/${projectId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  }),
}

export const testSuitesApi = {
  read: (suiteId) => request(`/api/v1/test-suites/${suiteId}`),
  list: (projectId) => request(`/api/v1/projects/${projectId}/test-suites`),
  create: (projectId, data) => request(`/api/v1/projects/${projectId}/test-suites`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  }),
  update: (suiteId, data) => request(`/api/v1/test-suites/${suiteId}`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  }),
  remove: (suiteId) => request(`/api/v1/test-suites/${suiteId}`, { method: 'DELETE' }),
}

export const scheduledRunsApi = {
  list: (suiteId) => request(`/api/v1/test-suites/${suiteId}/scheduled-runs`),
  create: (suiteId, data) => request(`/api/v1/test-suites/${suiteId}/scheduled-runs`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  update: (scheduleId, data) => request(`/api/v1/scheduled-runs/${scheduleId}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  runNow: (scheduleId) => request(`/api/v1/scheduled-runs/${scheduleId}/run-now`, { method: 'POST' }),
}

export const dashboardApi = {
  summary: (projectId = null) => request(`/api/v1/dashboard/summary${projectId ? `?project_id=${projectId}` : ''}`),
  projectSummary: (projectId) => request(`/api/v1/projects/${projectId}/summary`),
}

export const billingApi = {
  summary: () => request('/api/v1/billing/summary'),
  subscribe: () => request('/api/v1/billing/subscribe', { method: 'POST' }),
  sync: () => request('/api/v1/billing/sync', { method: 'POST' }),
  cancel: () => request('/api/v1/billing/cancel', { method: 'POST' }),
}

export const projectMembersApi = {
  list: (projectId) => request(`/api/v1/projects/${projectId}/members`),
  create: (projectId, data) => request(`/api/v1/projects/${projectId}/members`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  update: (projectId, userId, data) => request(`/api/v1/projects/${projectId}/members/${userId}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  remove: (projectId, userId) => request(`/api/v1/projects/${projectId}/members/${userId}`, { method: 'DELETE' }),
}

export const verificationRunsApi = {
  list: (suiteId) => request(`/api/v1/test-suites/${suiteId}/verification-runs`),
  create: (suiteId, data) => request(`/api/v1/test-suites/${suiteId}/verification-runs`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data), timeout: 90000,
  }),
  read: (runId) => request(`/api/v1/verification-runs/${runId}`),
  comparable: (suiteId) => request(`/api/v1/test-suites/${suiteId}/comparable-runs`),
  compare: (targetId, baselineId) => request(`/api/v1/verification-runs/${targetId}/compare?baseline_run_id=${encodeURIComponent(baselineId)}`),
  qualityGate: (runId) => request(`/api/v1/verification-runs/${runId}/quality-gate`),
  updateResult: (resultId, data) => request(`/api/v1/verification-results/${resultId}`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  }),
  analyze: (runId, data = {}) => request(`/api/v1/verification-runs/${runId}/analyze`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  }),
  analyzeResult: (resultId) => request(`/api/v1/verification-results/${resultId}/analyze`, {
    method: 'POST',
  }),
}

export const qualityGatesApi = {
  get: (projectId) => request(`/api/v1/projects/${projectId}/quality-gate`),
  update: (projectId, data) => request(`/api/v1/projects/${projectId}/quality-gate`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
}

export const testCasesApi = {
  list: (suiteId) => request(`/api/v1/test-suites/${suiteId}/test-cases`),
  create: (suiteId, data) => request(`/api/v1/test-suites/${suiteId}/test-cases`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  }),
  update: (caseId, data) => request(`/api/v1/test-cases/${caseId}`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  }),
  remove: (caseId) => request(`/api/v1/test-cases/${caseId}`, { method: 'DELETE' }),
}

export const requirementsApi = {
  list: (projectId, { includeDeprecated = false } = {}) => request(`/api/v1/projects/${projectId}/requirements${includeDeprecated ? '?include_deprecated=true' : ''}`),
  create: (projectId, data) => request(`/api/v1/projects/${projectId}/requirements`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  read: (requirementId) => request(`/api/v1/requirements/${requirementId}`),
  update: (requirementId, data) => request(`/api/v1/requirements/${requirementId}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  traceability: (projectId, filters = {}) => request(`/api/v1/projects/${projectId}/requirements/traceability?${new URLSearchParams(Object.entries({ include_deprecated: filters.includeDeprecated || undefined, status: filters.status, priority: filters.priority, category: filters.category, limit: filters.limit, offset: filters.offset }).filter(([, value]) => value !== undefined && value !== '')).toString()}`),
  linkTestCase: (requirementId, testCaseId) => request(`/api/v1/requirements/${requirementId}/test-cases/${testCaseId}`, { method: 'POST' }),
  unlinkTestCase: (requirementId, testCaseId) => request(`/api/v1/requirements/${requirementId}/test-cases/${testCaseId}`, { method: 'DELETE' }),
  linkIssue: (requirementId, issueId) => request(`/api/v1/requirements/${requirementId}/issues/${issueId}`, { method: 'POST' }),
  unlinkIssue: (requirementId, issueId) => request(`/api/v1/requirements/${requirementId}/issues/${issueId}`, { method: 'DELETE' }),
  exportTraceability: (projectId, includeDeprecated = false) => downloadBlob(`/api/v1/projects/${projectId}/requirements/traceability.csv${includeDeprecated ? '?include_deprecated=true' : ''}`, 'verigate-rtm.csv'),
}

export const issuesApi = {
  createFromResult: (resultId, data) => request(`/api/v1/verification-results/${resultId}/issues`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  }),
  listForProject: (projectId) => request(`/api/v1/projects/${projectId}/issues`),
  read: (issueId) => request(`/api/v1/issues/${issueId}`),
  update: (issueId, data) => request(`/api/v1/issues/${issueId}`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  }),
}

export const evidenceApi = {
  list: (resultId) => request(`/api/v1/verification-results/${resultId}/evidence`),
  create: (resultId, data) => request(`/api/v1/verification-results/${resultId}/evidence`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  remove: (evidenceId) => request(`/api/v1/evidence/${evidenceId}`, { method: 'DELETE' }),
  read: (evidenceId) => request(`/api/v1/evidence/${evidenceId}`),
}

export const reportsApi = {
  project: (projectId) => request(`/api/v1/projects/${projectId}/reports`),
  trend: (projectId) => request(`/api/v1/projects/${projectId}/reports/verification-trend`),
  issues: (projectId) => request(`/api/v1/projects/${projectId}/reports/issues`),
  flakyTests: (projectId) => request(`/api/v1/projects/${projectId}/reports/flaky-tests`),
  verificationReport: (verificationRunId, format = 'json') => request(`/api/v1/verification-runs/${verificationRunId}/report?format=${encodeURIComponent(format)}`),
  downloadVerificationReport: (verificationRunId) => downloadBlob(`/api/v1/verification-runs/${verificationRunId}/report?format=pdf`),
}

export const teamsApi = {
  list: () => request('/api/v1/teams'),
  create: (data) => request('/api/v1/teams', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  members: (teamId) => request(`/api/v1/teams/${teamId}/members`),
  update: (teamId, data) => request(`/api/v1/teams/${teamId}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  remove: (teamId) => request(`/api/v1/teams/${teamId}`, { method: 'DELETE' }),
  addMember: (teamId, data) => request(`/api/v1/teams/${teamId}/members`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
  removeMember: (teamId, userId) => request(`/api/v1/teams/${teamId}/members/${userId}`, { method: 'DELETE' }),
}

export const auditLogsApi = { list: (filters = {}) => request(`/api/v1/audit-logs?${new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString()}`), read: (logId) => request(`/api/v1/audit-logs/${logId}`) }

export const adminApi = {
  statistics: () => request('/api/v1/admin/statistics'),
  users: () => request('/api/v1/admin/users'),
  getUser: (userId) => request(`/api/v1/admin/users/${userId}`),
  updateUserRole: (userId, role) => request(`/api/v1/admin/users/${userId}/role`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ role }),
  }),
  updateUserStatus: (userId, isActive) => request(`/api/v1/admin/users/${userId}/status`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ is_active: isActive }),
  }),
  updateUserPlan: (userId, plan) => request(`/api/v1/admin/users/${userId}/plan`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ plan }),
  }),
  teams: () => request('/api/v1/admin/teams'),
  projects: () => request('/api/v1/admin/projects'),
  runs: (filters = {}) => request(`/api/v1/admin/verification-runs?${new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString()}`),
  issues: (filters = {}) => request(`/api/v1/admin/issues?${new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString()}`),
  auditLogs: (filters = {}) => request(`/api/v1/admin/audit-logs?${new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString()}`),
}

export const githubApi = {
  getProjectConfig: (projectId) => request(`/api/v1/projects/${projectId}/github`),
  updateProjectConfig: (projectId, data) => request(`/api/v1/projects/${projectId}/github`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  }),
  listProjectPrs: (projectId) => request(`/api/v1/projects/${projectId}/github/prs`),
  listPrVerifications: (projectId = null) => request(`/api/v1/github/pr-verifications${projectId ? `?project_id=${projectId}` : ''}`),
}
