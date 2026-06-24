const STORAGE_KEY = 'rag_chat_history'
const MAX_SESSIONS = 50
const API_BASE = '/api/chat/sessions'

export function cloneMessages(messages) {
  return JSON.parse(JSON.stringify(messages ?? []))
}

function normalizeSession(session) {
  const updatedAt = session.updatedAt || new Date().toISOString()
  return {
    ...session,
    createdAt: session.createdAt || updatedAt,
    updatedAt,
    messages: cloneMessages(session.messages),
  }
}

export function sortSessions(sessions) {
  return [...sessions].sort(
    (a, b) => new Date(b.createdAt) - new Date(a.createdAt),
  )
}

export function loadSessions() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return sortSessions(parsed.map(normalizeSession))
  } catch {
    return []
  }
}

export function saveSessions(sessions) {
  const trimmed = sortSessions(sessions).slice(0, MAX_SESSIONS)
  localStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed))
  return trimmed
}

export async function fetchSessionsFromApi() {
  const res = await fetch(API_BASE)
  if (!res.ok) {
    throw new Error(`Failed to load chat history (HTTP ${res.status})`)
  }
  const data = await res.json()
  const sessions = (data.sessions || []).map(normalizeSession)
  saveSessions(sessions)
  return sortSessions(sessions)
}

export async function saveSessionToApi(session) {
  const payload = normalizeSession(session)
  const res = await fetch(`${API_BASE}/${encodeURIComponent(payload.id)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) {
    throw new Error(`Failed to save chat session (HTTP ${res.status})`)
  }
  return normalizeSession(await res.json())
}

export async function deleteSessionFromApi(sessionId) {
  const res = await fetch(`${API_BASE}/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
  })
  if (!res.ok && res.status !== 404) {
    throw new Error(`Failed to delete chat session (HTTP ${res.status})`)
  }
}

export async function migrateLocalSessionsToApi(localSessions) {
  for (const session of sortSessions(localSessions)) {
    await saveSessionToApi(session)
  }
}

export function createSessionId() {
  return `chat-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`
}

export function deriveTitle(messages) {
  const firstUser = messages.find(m => m.role === 'user' && m.content?.trim())
  if (!firstUser) return 'New chat'
  const text = firstUser.content.trim()
  return text.length > 48 ? `${text.slice(0, 48)}…` : text
}

export function formatSessionDate(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''

  const now = new Date()
  const sameDay = d.toDateString() === now.toDateString()
  if (sameDay) {
    return d.toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })
  }
  return d.toLocaleString([], {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function createEmptySession() {
  const now = new Date().toISOString()
  return {
    id: createSessionId(),
    title: 'New chat',
    updatedAt: now,
    createdAt: now,
    messages: [],
  }
}

export function messagesEqual(a, b) {
  return JSON.stringify(a ?? []) === JSON.stringify(b ?? [])
}

export function upsertSession(sessions, session, { resort = true } = {}) {
  const idx = sessions.findIndex(s => s.id === session.id)
  let next
  if (idx >= 0) {
    next = [...sessions]
    next[idx] = session
  } else {
    next = [session, ...sessions]
  }
  if (resort) {
    next = sortSessions(next)
  }
  return saveSessions(next)
}

export function removeSession(sessions, sessionId) {
  return saveSessions(sessions.filter(s => s.id !== sessionId))
}
