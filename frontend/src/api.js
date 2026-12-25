const API_BASE = ''

async function req(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  if (!res.ok) {
    const errText = await res.text()
    throw new Error(errText || `HTTP ${res.status}`)
  }
  return res.json()
}

export const api = {
  health: () => req('/api/health'),
  metrics: () => req('/api/metrics'),
  listConversations: (params = {}) => {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v && v !== 'all') qs.set(k, v)
    })
    return req(`/api/conversations?${qs.toString()}`)
  },
  getConversation: (id) => req(`/api/conversations/${id}`),
  sendCustomerMessage: (id, text) =>
    req(`/api/conversations/${id}/messages`, { method: 'POST', body: JSON.stringify({ text }) }),
  toggleTakeover: (id, enabled) =>
    req(`/api/conversations/${id}/takeover`, { method: 'POST', body: JSON.stringify({ enabled }) }),
  sendOpsReply: (id, text, agent_name = 'Fatima (Ops)') =>
    req(`/api/conversations/${id}/ops-reply`, { method: 'POST', body: JSON.stringify({ text, agent_name }) }),
  sendReminder: (id) => req(`/api/conversations/${id}/remind`, { method: 'POST' }),
  voiceFallback: (id) => req(`/api/conversations/${id}/voice-fallback`, { method: 'POST' }),
  seedSample: (limit = 12) => req(`/api/conversations/seed-sample?limit=${limit}`, { method: 'POST' }),
  pollTms: (tms_api_key, max_pages = 1) =>
    req('/api/tms/poll', { method: 'POST', body: JSON.stringify({ tms_api_key, max_pages }) }),
  listBrands: () => req('/api/brands'),
  updateBrand: (brand, cfg) =>
    req(`/api/brands/${encodeURIComponent(brand)}`, { method: 'PUT', body: JSON.stringify(cfg) }),
  evalReport: () => req('/api/eval/report'),
}
