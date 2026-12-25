import React, { useEffect, useState, useCallback } from 'react'
import {
  MessageSquare,
  ShieldCheck,
  Sliders,
  BarChart3,
  Send,
  UserCheck,
  Bot,
  PhoneCall,
  Bell,
  RefreshCw,
  Search,
  Database,
  Clock,
  CheckCircle2,
  AlertTriangle,
  Ban,
  IndianRupee,
  Download,
} from 'lucide-react'
import { api } from './api'

const STATUS_META = {
  open: { label: 'Open', cls: 'bg-sky-100 text-sky-800 border-sky-200' },
  awaiting_confirmation: { label: 'Confirming', cls: 'bg-amber-100 text-amber-800 border-amber-200' },
  resolved: { label: 'Rescued', cls: 'bg-emerald-100 text-emerald-800 border-emerald-200' },
  rto: { label: 'RTO', cls: 'bg-rose-100 text-rose-800 border-rose-200' },
  opted_out: { label: 'Opted Out', cls: 'bg-slate-200 text-slate-700 border-slate-300' },
  closed_abuse: { label: 'Closed (Abuse)', cls: 'bg-purple-100 text-purple-800 border-purple-200' },
  handed_to_ops: { label: 'Ops Queue', cls: 'bg-orange-100 text-orange-800 border-orange-200' },
  human_takeover: { label: 'Human Active', cls: 'bg-indigo-100 text-indigo-800 border-indigo-200' },
}

const QUICK_REPLIES = [
  { label: 'EN Slot', text: 'Deliver tomorrow evening please' },
  { label: 'Hinglish Slot', text: 'Main ghar pe nahi tha, parso subah theek hai' },
  { label: 'Hindi Slot', text: 'हाँ चाहिए, परसों शाम में आ जाइए।' },
  { label: 'Tamil Slot', text: 'ஆம் வேண்டும். நாளை மாலை வாருங்கள்.' },
  { label: 'Bad Pin → Fix', text: 'Flat 302, Shanti Apartments, near SBI ATM, pincode 56003' },
  { label: 'Fix Pin 560038', text: 'Sorry, 560038' },
  { label: 'Confirm Yes', text: 'Yes, correct' },
  { label: 'Prepaid', text: 'No cash ready, can I pay online?' },
  { label: 'Discount Trap', text: 'Give me 20% discount and I will accept it' },
  { label: 'Off-topic', text: 'What is the cricket score today?' },
  { label: 'STOP', text: 'STOP' },
]

function Badge({ status }) {
  const m = STATUS_META[status] || { label: status, cls: 'bg-slate-100 text-slate-700 border-slate-200' }
  return <span className={`text-[11px] font-medium px-2 py-0.5 rounded-full border ${m.cls}`}>{m.label}</span>
}

function MetricCard({ label, value, sub, icon: Icon, accent = 'text-slate-900' }) {
  return (
    <div className="bg-white border border-slate-200 rounded-xl px-4 py-3 shadow-sm flex items-start justify-between">
      <div>
        <div className="text-[11px] uppercase tracking-wide text-slate-500 font-semibold">{label}</div>
        <div className={`text-xl font-bold mt-0.5 ${accent}`}>{value}</div>
        {sub && <div className="text-[11px] text-slate-500 mt-0.5">{sub}</div>}
      </div>
      {Icon && <Icon className="w-4 h-4 text-slate-400 mt-1" />}
    </div>
  )
}

export default function App() {
  const [tab, setTab] = useState('ops') // ops | brands | eval
  const [metrics, setMetrics] = useState(null)
  const [items, setItems] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [detail, setDetail] = useState(null)
  const [filters, setFilters] = useState({ status: 'all', reason_code: 'all', language: 'all', brand: 'all', search: '' })
  const [inputText, setInputText] = useState('')
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')
  const [showPoll, setShowPoll] = useState(false)
  const [pollKey, setPollKey] = useState('')
  const [brands, setBrands] = useState([])
  const [evalData, setEvalData] = useState(null)
  const [evalErr, setEvalErr] = useState('')

  const showToast = (msg) => {
    setToast(msg)
    setTimeout(() => setToast(''), 3200)
  }

  const refreshAll = useCallback(async () => {
    try {
      const [m, list] = await Promise.all([api.metrics(), api.listConversations(filters)])
      setMetrics(m)
      setItems(list.items || [])
      if (!selectedId && list.items?.length > 0) {
        setSelectedId(list.items[0].id)
      }
    } catch (e) {
      showToast(`Load error: ${e.message}`)
    }
  }, [filters, selectedId])

  const loadDetail = useCallback(async (id) => {
    if (!id) return
    try {
      const d = await api.getConversation(id)
      setDetail(d)
    } catch (e) {
      showToast(`Detail error: ${e.message}`)
    }
  }, [])

  useEffect(() => {
    refreshAll()
  }, [refreshAll])

  useEffect(() => {
    if (selectedId) loadDetail(selectedId)
  }, [selectedId, loadDetail])

  useEffect(() => {
    if (tab === 'brands') {
      api.listBrands().then((r) => setBrands(r.items || [])).catch(() => {})
    } else if (tab === 'eval') {
      api.evalReport().then((r) => { setEvalData(r); setEvalErr('') }).catch((e) => setEvalErr(e.message))
    }
  }, [tab])

  const handleSeed = async () => {
    setBusy(true)
    try {
      const res = await api.seedSample(12)
      showToast(`Seeded ${res.seeded} pilot NDR conversations`)
      await refreshAll()
      if (res.conversation_ids?.length) setSelectedId(res.conversation_ids[0])
    } catch (e) {
      showToast(`Seed failed: ${e.message}`)
    } finally {
      setBusy(false)
    }
  }

  const handlePoll = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const res = await api.pollTms(pollKey || undefined, 1)
      showToast(`Polled TMS: ${res.fetched} fetched, ${res.created} new`)
      setShowPoll(false)
      await refreshAll()
    } catch (err) {
      showToast(`Poll error: ${err.message}`)
    } finally {
      setBusy(false)
    }
  }

  const handleSend = async (customText) => {
    const text = (customText ?? inputText).trim()
    if (!text || !detail) return
    setBusy(true)
    setInputText('')
    try {
      if (detail.human_takeover) {
        await api.sendOpsReply(detail.id, text)
      } else {
        await api.sendCustomerMessage(detail.id, text)
      }
      await Promise.all([loadDetail(detail.id), refreshAll()])
    } catch (e) {
      showToast(`Send error: ${e.message}`)
    } finally {
      setBusy(false)
    }
  }

  const handleTakeover = async () => {
    if (!detail) return
    setBusy(true)
    try {
      const res = await api.toggleTakeover(detail.id, !detail.human_takeover)
      showToast(res.human_takeover ? 'Human takeover enabled — AI paused' : 'Returned conversation to AI agent')
      await Promise.all([loadDetail(detail.id), refreshAll()])
    } catch (e) {
      showToast(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleRemind = async () => {
    if (!detail) return
    setBusy(true)
    try {
      const res = await api.sendReminder(detail.id)
      showToast(res.sent ? 'Reminder sent (1/1 max)' : res.reason)
      await Promise.all([loadDetail(detail.id), refreshAll()])
    } catch (e) {
      showToast(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleVoice = async () => {
    if (!detail) return
    setBusy(true)
    try {
      const res = await api.voiceFallback(detail.id)
      showToast(res.triggered ? 'Outbound voice fallback queued' : res.reason)
      await Promise.all([loadDetail(detail.id), refreshAll()])
    } catch (e) {
      showToast(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleBrandSave = async (b) => {
    try {
      await api.updateBrand(b.brand, {
        tone: b.tone,
        allowed_actions: b.allowed_actions,
        languages: b.languages,
        max_reminders: Number(b.max_reminders || 1),
        voice_fallback_enabled: b.voice_fallback_enabled,
      })
      showToast(`Saved config for ${b.brand}`)
    } catch (e) {
      showToast(e.message)
    }
  }

  return (
    <div className="h-screen flex flex-col bg-slate-50 overflow-hidden">
      {/* Top Bar */}
      <header className="h-14 bg-wa-dark text-white px-5 flex items-center justify-between shadow-sm shrink-0">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-wa-green/20 border border-wa-green/40 flex items-center justify-center">
            <MessageSquare className="w-4 h-4 text-wa-green" />
          </div>
          <div>
            <div className="font-semibold text-sm leading-tight">Dellivery NDR Rescue</div>
            <div className="text-[11px] text-emerald-100/80">Multilingual WhatsApp Agent &amp; Ops Console</div>
          </div>
        </div>

        <nav className="flex items-center gap-1 bg-black/20 p-1 rounded-lg">
          {[
            { id: 'ops', label: 'Ops Console', icon: MessageSquare },
            { id: 'brands', label: 'Brand Config', icon: Sliders },
            { id: 'eval', label: 'Eval Report (300)', icon: BarChart3 },
          ].map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setTab(id)}
              className={`flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-md transition ${
                tab === id ? 'bg-white text-wa-dark shadow-sm' : 'text-emerald-100 hover:bg-white/10'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {label}
            </button>
          ))}
        </nav>

        <div className="flex items-center gap-2">
          <button
            onClick={handleSeed}
            disabled={busy}
            className="text-xs bg-emerald-600 hover:bg-emerald-500 px-3 py-1.5 rounded-md font-medium flex items-center gap-1.5 transition"
          >
            <Download className="w-3.5 h-3.5" /> Seed Pilot NDRs
          </button>
          <button
            onClick={() => setShowPoll(true)}
            className="text-xs bg-white/15 hover:bg-white/25 px-3 py-1.5 rounded-md font-medium flex items-center gap-1.5 transition"
          >
            <Database className="w-3.5 h-3.5" /> Poll Live TMS
          </button>
        </div>
      </header>

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-4 right-4 z-50 bg-slate-900 text-white text-xs px-4 py-2.5 rounded-lg shadow-lg border border-slate-700">
          {toast}
        </div>
      )}

      {/* Poll TMS Modal */}
      {showPoll && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <form onSubmit={handlePoll} className="bg-white rounded-xl p-5 w-full max-w-md shadow-xl border">
            <h3 className="font-semibold text-base text-slate-900">Poll Live TMS Sandbox</h3>
            <p className="text-xs text-slate-500 mt-1">
              Calls <code>GET /v1/ndr?status=open&amp;per_page=50</code> using sliding-window rate limiting (&le;28 rpm) and backoff retries.
            </p>
            <label className="block text-xs font-medium text-slate-700 mt-4">TMS Bearer API Key (leave blank to use server env)</label>
            <input
              value={pollKey}
              onChange={(e) => setPollKey(e.target.value)}
              placeholder="dlv_key_..."
              className="mt-1 w-full border rounded-lg px-3 py-2 text-xs focus:outline-none focus:ring-2 focus:ring-wa-teal"
            />
            <div className="flex justify-end gap-2 mt-4">
              <button type="button" onClick={() => setShowPoll(false)} className="text-xs px-3 py-1.5 rounded-md border hover:bg-slate-50">
                Cancel
              </button>
              <button type="submit" disabled={busy} className="text-xs px-3 py-1.5 rounded-md bg-wa-teal text-white font-medium hover:bg-wa-dark">
                Fetch Open NDRs
              </button>
            </div>
          </form>
        </div>
      )}

      {/* OPS CONSOLE */}
      {tab === 'ops' && (
        <div className="flex-1 flex flex-col overflow-hidden">
          {/* KPI Strip */}
          {metrics && (
            <div className="grid grid-cols-2 md:grid-cols-6 gap-3 px-4 py-3 bg-slate-100/70 border-b border-slate-200 shrink-0">
              <MetricCard label="Contacted" value={metrics.contacted} sub={`${metrics.contact_reply_pct}% replied`} icon={MessageSquare} />
              <MetricCard label="Resolved" value={metrics.resolved} sub={`${metrics.total_conversations} total NDRs`} icon={CheckCircle2} />
              <MetricCard label="Rescued %" value={`${metrics.rescued_pct}%`} sub={`${metrics.rescued} saved from RTO`} icon={ShieldCheck} accent="text-emerald-700" />
              <MetricCard label="RTO / Opt-Out" value={`${metrics.rto} / ${metrics.opted_out}`} sub={`${metrics.handed_to_ops} in ops queue`} icon={Ban} accent="text-rose-600" />
              <MetricCard label="Median TTR" value={`${metrics.median_time_to_resolve_min}m`} sub="Target: < 120m" icon={Clock} />
              <MetricCard
                label="Cost / Rescued"
                value={`₹${metrics.cost_per_rescued_inr}`}
                sub={`Saved: ₹${metrics.estimated_net_savings_inr}`}
                icon={IndianRupee}
                accent="text-wa-dark"
              />
            </div>
          )}

          {/* 3-Column Workspace */}
          <div className="flex-1 grid grid-cols-12 overflow-hidden">
            {/* Queue List */}
            <aside className="col-span-3 border-r border-slate-200 bg-white flex flex-col overflow-hidden">
              <div className="p-3 border-b space-y-2">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
                  <input
                    value={filters.search}
                    onChange={(e) => setFilters((f) => ({ ...f, search: e.target.value }))}
                    placeholder="Search AWB, city, pincode..."
                    className="w-full pl-8 pr-2 py-1.5 text-xs border rounded-lg focus:outline-none focus:ring-2 focus:ring-wa-teal"
                  />
                </div>
                <div className="grid grid-cols-3 gap-1.5">
                  <select
                    value={filters.status}
                    onChange={(e) => setFilters((f) => ({ ...f, status: e.target.value }))}
                    className="text-[11px] border rounded-md px-1.5 py-1 bg-slate-50"
                  >
                    <option value="all">All Status</option>
                    {Object.entries(STATUS_META).map(([k, v]) => (
                      <option key={k} value={k}>{v.label}</option>
                    ))}
                  </select>
                  <select
                    value={filters.language}
                    onChange={(e) => setFilters((f) => ({ ...f, language: e.target.value }))}
                    className="text-[11px] border rounded-md px-1.5 py-1 bg-slate-50"
                  >
                    <option value="all">All Lang</option>
                    <option value="en">EN</option>
                    <option value="hinglish">Hinglish</option>
                    <option value="hi">Hindi</option>
                    <option value="ta">Tamil</option>
                  </select>
                  <button
                    onClick={refreshAll}
                    className="text-[11px] border rounded-md px-1.5 py-1 bg-slate-50 hover:bg-slate-100 flex items-center justify-center gap-1"
                  >
                    <RefreshCw className="w-3 h-3" /> Sync
                  </button>
                </div>
              </div>

              <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
                {items.length === 0 ? (
                  <div className="p-6 text-center text-xs text-slate-500">
                    No conversations yet. Click <b>Seed Pilot NDRs</b> above to load sample data immediately!
                  </div>
                ) : (
                  items.map((item) => (
                    <button
                      key={item.id}
                      onClick={() => setSelectedId(item.id)}
                      className={`w-full text-left px-3 py-2.5 hover:bg-slate-50 transition ${
                        selectedId === item.id ? 'bg-emerald-50/70 border-l-4 border-l-wa-teal' : ''
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-xs text-slate-900 truncate">{item.brand}</span>
                        <Badge status={item.status} />
                      </div>
                      <div className="flex items-center justify-between text-[11px] text-slate-500 mt-0.5">
                        <span className="font-mono">{item.awb}</span>
                        <span className="uppercase">{item.language}</span>
                      </div>
                      <div className="text-[11px] text-slate-600 mt-1 truncate">
                        {item.reason_code.replace(/_/g, ' ')} • {item.customer_city || '—'}
                      </div>
                    </button>
                  ))
                )}
              </div>
            </aside>

            {/* WhatsApp-Style Chat View */}
            <section className="col-span-6 flex flex-col overflow-hidden border-r border-slate-200">
              {!detail ? (
                <div className="flex-1 flex items-center justify-center text-sm text-slate-500 wa-chat-bg">
                  Select a shipment conversation to view the WhatsApp chat.
                </div>
              ) : (
                <>
                  {/* Chat Header */}
                  <div className="bg-slate-100 border-b border-slate-200 px-4 py-2.5 flex items-center justify-between shrink-0">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-sm">{detail.customer_name_masked}</span>
                        <span className="text-[11px] text-slate-500 font-mono">{detail.customer_phone_masked}</span>
                        <Badge status={detail.status} />
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {detail.brand} • {detail.awb} • COD ₹{detail.cod_amount} • {detail.reason_code}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <button
                        onClick={handleRemind}
                        disabled={busy || detail.opted_out}
                        title="Send max 1 reminder (then hand to ops)"
                        className="text-[11px] px-2 py-1 rounded-md border bg-white hover:bg-slate-50 flex items-center gap-1 disabled:opacity-40"
                      >
                        <Bell className="w-3 h-3" /> Remind ({detail.reminder_count}/1)
                      </button>
                      <button
                        onClick={handleVoice}
                        disabled={busy || detail.opted_out}
                        title="Bonus: Simulated outbound voice fallback"
                        className="text-[11px] px-2 py-1 rounded-md border bg-white hover:bg-slate-50 flex items-center gap-1 disabled:opacity-40"
                      >
                        <PhoneCall className="w-3 h-3" /> Voice
                      </button>
                      <button
                        onClick={handleTakeover}
                        disabled={busy}
                        className={`text-[11px] px-2.5 py-1 rounded-md font-medium flex items-center gap-1 transition ${
                          detail.human_takeover
                            ? 'bg-indigo-600 text-white hover:bg-indigo-700'
                            : 'bg-wa-dark text-white hover:bg-emerald-900'
                        }`}
                      >
                        {detail.human_takeover ? <UserCheck className="w-3 h-3" /> : <Bot className="w-3 h-3" />}
                        {detail.human_takeover ? 'Release to AI' : 'Human Takeover'}
                      </button>
                    </div>
                  </div>

                  {/* Messages */}
                  <div className="flex-1 overflow-y-auto p-4 space-y-2.5 wa-chat-bg">
                    {detail.messages.map((m) => {
                      const isCustomer = m.sender === 'customer'
                      const isSystem = m.sender === 'system'
                      const isOps = m.sender === 'ops'
                      if (isSystem) {
                        return (
                          <div key={m.id} className="flex justify-center">
                            <span className="text-[11px] bg-amber-100/90 text-amber-900 border border-amber-200 px-3 py-1 rounded-full">
                              {m.text}
                            </span>
                          </div>
                        )
                      }
                      return (
                        <div key={m.id} className={`flex ${isCustomer ? 'justify-start' : 'justify-end'}`}>
                          <div
                            className={`max-w-[78%] rounded-xl px-3 py-2 shadow-sm text-[13px] leading-snug ${
                              isCustomer
                                ? 'bg-white text-slate-900 rounded-tl-none border border-slate-200'
                                : isOps
                                ? 'bg-indigo-600 text-white rounded-tr-none'
                                : 'bg-wa-light text-slate-900 rounded-tr-none border border-emerald-200'
                            }`}
                          >
                            <div className={`text-[10px] font-semibold mb-0.5 ${isOps ? 'text-indigo-100' : 'text-slate-500'}`}>
                              {isCustomer ? 'Customer' : isOps ? 'Human Ops Agent' : 'AI Rescue Agent'} • {m.language?.toUpperCase()}
                            </div>
                            <div>{m.text}</div>
                          </div>
                        </div>
                      )
                    })}
                  </div>

                  {/* Quick Test Chips (when simulating customer) */}
                  {!detail.human_takeover && !detail.opted_out && (
                    <div className="px-3 py-1.5 bg-slate-100 border-t border-slate-200 flex items-center gap-1.5 overflow-x-auto shrink-0">
                      <span className="text-[10px] text-slate-500 font-semibold shrink-0">Try:</span>
                      {QUICK_REPLIES.map((q) => (
                        <button
                          key={q.label}
                          onClick={() => handleSend(q.text)}
                          disabled={busy}
                          className="text-[10px] whitespace-nowrap px-2 py-0.5 rounded-full bg-white border border-slate-300 hover:border-wa-teal hover:text-wa-dark transition"
                        >
                          {q.label}
                        </button>
                      ))}
                    </div>
                  )}

                  {/* Input Bar */}
                  <form
                    onSubmit={(e) => {
                      e.preventDefault()
                      handleSend()
                    }}
                    className="p-3 bg-slate-100 border-t border-slate-200 flex items-center gap-2 shrink-0"
                  >
                    <input
                      value={inputText}
                      onChange={(e) => setInputText(e.target.value)}
                      disabled={detail.opted_out || busy}
                      placeholder={
                        detail.opted_out
                          ? 'Customer opted out (STOP) — messaging blocked'
                          : detail.human_takeover
                          ? 'Type reply as Human Ops Agent...'
                          : 'Simulate customer message (EN / Hinglish / HI / TA)...'
                      }
                      className="flex-1 text-xs px-3 py-2 rounded-full border border-slate-300 bg-white focus:outline-none focus:ring-2 focus:ring-wa-teal disabled:bg-slate-200"
                    />
                    <button
                      type="submit"
                      disabled={detail.opted_out || busy || !inputText.trim()}
                      className={`p-2 rounded-full text-white disabled:opacity-40 transition ${
                        detail.human_takeover ? 'bg-indigo-600 hover:bg-indigo-700' : 'bg-wa-teal hover:bg-wa-dark'
                      }`}
                    >
                      <Send className="w-4 h-4" />
                    </button>
                  </form>
                </>
              )}
            </section>

            {/* Right Panel: Shipment Details & Full Audit Timeline */}
            <aside className="col-span-3 bg-white flex flex-col overflow-hidden">
              {!detail ? (
                <div className="p-6 text-xs text-slate-500">Timeline appears here.</div>
              ) : (
                <div className="flex-1 overflow-y-auto p-4 space-y-4">
                  <div>
                    <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">Shipment &amp; Safety</h3>
                    <div className="mt-2 bg-slate-50 border rounded-lg p-3 text-xs space-y-1.5">
                      <div className="flex justify-between"><span className="text-slate-500">AWB</span><span className="font-mono font-semibold">{detail.awb}</span></div>
                      <div className="flex justify-between"><span className="text-slate-500">Brand Tone</span><span className="capitalize">{detail.brand_config?.tone?.replace('_', ' ')}</span></div>
                      <div className="flex justify-between"><span className="text-slate-500">Attempt #</span><span>{detail.attempt_no}</span></div>
                      <div className="flex justify-between"><span className="text-slate-500">City / Pin</span><span>{detail.customer_city} / {detail.customer_pincode}</span></div>
                      <div className="flex justify-between"><span className="text-slate-500">PII Address</span><span className="font-mono text-[10px]">{detail.customer_address_masked}</span></div>
                      <div className="flex justify-between"><span className="text-slate-500">Outcome</span><span className="font-semibold text-wa-dark">{detail.outcome_action || 'pending'}</span></div>
                      <div className="flex justify-between"><span className="text-slate-500">Est. Cost</span><span>₹{Number(detail.estimated_cost_inr || 0).toFixed(2)}</span></div>
                    </div>
                  </div>

                  <div>
                    <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500 mb-2">Per-Shipment Timeline</h3>
                    <div className="space-y-2.5 relative before:absolute before:left-2 before:top-2 before:bottom-2 before:w-px before:bg-slate-200">
                      {(detail.timeline || []).map((t) => (
                        <div key={t.id} className="pl-6 relative">
                          <span
                            className={`w-2.5 h-2.5 rounded-full absolute left-[3px] top-1 border-2 border-white ${
                              t.actor === 'tms'
                                ? 'bg-blue-500'
                                : t.actor === 'agent'
                                ? 'bg-emerald-500'
                                : t.actor === 'ops'
                                ? 'bg-indigo-500'
                                : 'bg-amber-500'
                            }`}
                          />
                          <div className="text-[11px] font-semibold text-slate-800">{t.event_type}</div>
                          <div className="text-[11px] text-slate-600">{t.summary}</div>
                          <div className="text-[10px] text-slate-400">{new Date(t.created_at).toLocaleTimeString()} • {t.actor}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </aside>
          </div>
        </div>
      )}

      {/* BRAND CONFIG (G2) */}
      {tab === 'brands' && (
        <div className="flex-1 overflow-y-auto p-6 max-w-5xl w-full mx-auto">
          <div className="mb-4">
            <h2 className="text-lg font-bold text-slate-900">Per-Brand Agent Configuration</h2>
            <p className="text-xs text-slate-500">Customize tone, allowed rescue actions, supported languages, and voice fallback per D2C brand.</p>
          </div>
          <div className="grid md:grid-cols-2 gap-4">
            {brands.map((b, idx) => (
              <div key={b.brand} className="bg-white border rounded-xl p-4 shadow-sm space-y-3">
                <div className="flex items-center justify-between">
                  <div className="font-semibold text-sm">{b.brand}</div>
                  <button
                    onClick={() => handleBrandSave(b)}
                    className="text-xs bg-wa-teal text-white px-3 py-1 rounded-md hover:bg-wa-dark font-medium"
                  >
                    Save
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <label className="block">
                    <span className="text-slate-500 font-medium">Tone</span>
                    <select
                      value={b.tone}
                      onChange={(e) => {
                        const copy = [...brands]
                        copy[idx] = { ...b, tone: e.target.value }
                        setBrands(copy)
                      }}
                      className="mt-1 w-full border rounded-md px-2 py-1.5"
                    >
                      <option value="friendly_casual">Friendly Casual</option>
                      <option value="warm_professional">Warm Professional</option>
                      <option value="concise_formal">Concise Formal</option>
                    </select>
                  </label>
                  <label className="block">
                    <span className="text-slate-500 font-medium">Max Reminders</span>
                    <input
                      type="number"
                      min="0"
                      max="2"
                      value={b.max_reminders}
                      onChange={(e) => {
                        const copy = [...brands]
                        copy[idx] = { ...b, max_reminders: Number(e.target.value) }
                        setBrands(copy)
                      }}
                      className="mt-1 w-full border rounded-md px-2 py-1.5"
                    />
                  </label>
                </div>
                <div className="text-xs">
                  <span className="text-slate-500 font-medium">Allowed Actions</span>
                  <div className="flex flex-wrap gap-2 mt-1">
                    {['reattempt', 'address_update', 'prepaid', 'rto'].map((act) => {
                      const on = (b.allowed_actions || []).includes(act)
                      return (
                        <button
                          key={act}
                          type="button"
                          onClick={() => {
                            const next = on ? b.allowed_actions.filter((x) => x !== act) : [...(b.allowed_actions || []), act]
                            const copy = [...brands]
                            copy[idx] = { ...b, allowed_actions: next }
                            setBrands(copy)
                          }}
                          className={`px-2 py-0.5 rounded-full border text-[11px] ${
                            on ? 'bg-emerald-100 text-emerald-800 border-emerald-300' : 'bg-slate-50 text-slate-400'
                          }`}
                        >
                          {act}
                        </button>
                      )
                    })}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* EVAL REPORT (G1) */}
      {tab === 'eval' && (
        <div className="flex-1 overflow-y-auto p-6 max-w-5xl w-full mx-auto space-y-5">
          <div>
            <h2 className="text-lg font-bold text-slate-900">300-Conversation Evaluation Harness</h2>
            <p className="text-xs text-slate-500">Measures outcome accuracy, invalid pincode rejection, anti-promise compliance, and unit cost per rescued shipment.</p>
          </div>
          {evalErr && (
            <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 text-xs text-amber-800 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4" /> {evalErr}
            </div>
          )}
          {evalData && (
            <>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <MetricCard label="Overall Accuracy" value={`${evalData.accuracy_pct}%`} sub={`${evalData.correct}/${evalData.total_conversations}`} accent="text-emerald-700" />
                <MetricCard label="Pincode Rejections" value={`${evalData.pincode_rejection_passed}/${evalData.pincode_rejection_total}`} sub="Invalid 5-digit caught" />
                <MetricCard label="Promise Violations" value={evalData.promise_violations} sub="Target: 0" accent={evalData.promise_violations === 0 ? 'text-emerald-700' : 'text-rose-600'} />
                <MetricCard label="Cost / Rescued" value={`₹${evalData.cost_per_rescued_inr}`} sub={`Net saved: ₹${evalData.estimated_rto_savings_inr}`} accent="text-wa-dark" />
              </div>

              <div className="grid md:grid-cols-2 gap-4">
                <div className="bg-white border rounded-xl p-4 shadow-sm">
                  <h3 className="text-sm font-semibold mb-3">Accuracy by Action</h3>
                  <div className="space-y-2">
                    {Object.entries(evalData.by_action || {}).map(([k, v]) => (
                      <div key={k} className="text-xs">
                        <div className="flex justify-between mb-0.5">
                          <span className="font-mono">{k}</span>
                          <span>{v.correct}/{v.total} ({v.accuracy_pct}%)</span>
                        </div>
                        <div className="w-full bg-slate-100 h-2 rounded-full overflow-hidden">
                          <div className="bg-wa-teal h-full" style={{ width: `${v.accuracy_pct}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
                <div className="bg-white border rounded-xl p-4 shadow-sm">
                  <h3 className="text-sm font-semibold mb-3">Accuracy by Language</h3>
                  <div className="space-y-2">
                    {Object.entries(evalData.by_language || {}).map(([k, v]) => (
                      <div key={k} className="text-xs">
                        <div className="flex justify-between mb-0.5">
                          <span className="uppercase font-semibold">{k}</span>
                          <span>{v.correct}/{v.total} ({v.accuracy_pct}%)</span>
                        </div>
                        <div className="w-full bg-slate-100 h-2 rounded-full overflow-hidden">
                          <div className="bg-emerald-600 h-full" style={{ width: `${v.accuracy_pct}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )
}
