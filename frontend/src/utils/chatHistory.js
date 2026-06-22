const STORAGE_KEY = 'rag_chat_history'
const MAX_SESSIONS = 50

export function loadSessions() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

export function saveSessions(sessions) {
  const trimmed = sessions.slice(0, MAX_SESSIONS)
  localStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed))
  return trimmed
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
  const now = new Date()
  const sameDay = d.toDateString() === now.toDateString()
  if (sameDay) {
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  }
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' })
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

export function upsertSession(sessions, session) {
  const idx = sessions.findIndex(s => s.id === session.id)
  let next
  if (idx >= 0) {
    next = [...sessions]
    next[idx] = session
  } else {
    next = [session, ...sessions]
  }
  next.sort((a, b) => new Date(b.updatedAt) - new Date(a.updatedAt))
  return saveSessions(next)
}

export function removeSession(sessions, sessionId) {
  return saveSessions(sessions.filter(s => s.id !== sessionId))
}
