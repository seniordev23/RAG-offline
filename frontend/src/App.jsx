import React, { useState, useRef, useEffect, useCallback } from 'react'
import ChatMessage from './components/ChatMessage.jsx'
import ReindexButton from './components/ReindexButton.jsx'
import RightSidebar from './components/RightSidebar.jsx'
import ChatHistorySidebar from './components/ChatHistorySidebar.jsx'
import { sourceKey } from './utils/documents.js'
import {
  loadSessions,
  createEmptySession,
  deriveTitle,
  upsertSession,
  removeSession,
  cloneMessages,
  messagesEqual,
  fetchSessionsFromApi,
  saveSessionToApi,
  deleteSessionFromApi,
  migrateLocalSessionsToApi,
  sortSessions,
} from './utils/chatHistory.js'
import { getEnglishValidationError } from './utils/language.js'

const HINT_QUESTIONS = [
  'What is Biosafety?',
  'Why is it important to know about biosafety?',
  'What are the company policies on data privacy?',
]

function Toast({ message, type, onHide }) {
  useEffect(() => {
    const t = setTimeout(onHide, 4000)
    return () => clearTimeout(t)
  }, [onHide])
  return <div className={`toast ${type}`}>{message}</div>
}

function flushSession(sessions, sessionId, msgs) {
  const existing = sessions.find(s => s.id === sessionId)
  if (!existing) return sessions
  const now = new Date().toISOString()
  const changed = !messagesEqual(existing.messages, msgs)
  return upsertSession(sessions, {
    ...existing,
    id: sessionId,
    title: deriveTitle(msgs),
    createdAt: existing.createdAt ?? now,
    updatedAt: changed ? now : existing.updatedAt,
    messages: cloneMessages(msgs),
  })
}

function buildSessionRecord(existing, sessionId, msgs) {
  const now = new Date().toISOString()
  const changed = !existing || !messagesEqual(existing.messages, msgs)
  return {
    ...(existing || createEmptySession()),
    id: sessionId,
    title: deriveTitle(msgs),
    createdAt: existing?.createdAt ?? now,
    updatedAt: changed ? now : (existing?.updatedAt ?? now),
    messages: cloneMessages(msgs),
  }
}

export default function App() {
  const [historyReady, setHistoryReady] = useState(false)
  const [sessions, setSessions] = useState([])
  const [activeSessionId, setActiveSessionId] = useState(null)
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [toast, setToast] = useState(null)
  const [statusRefresh, setStatusRefresh] = useState(0)
  const [selectedSource, setSelectedSource] = useState(null)
  const [selectedSourceKey, setSelectedSourceKey] = useState(null)

  const chatEndRef = useRef(null)
  const textareaRef = useRef(null)
  const chatAbortRef = useRef(null)
  const skipNextPersistRef = useRef(false)
  const saveTimerRef = useRef(null)

  const scheduleServerSave = useCallback((session) => {
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
    saveTimerRef.current = setTimeout(() => {
      saveSessionToApi(session).catch(() => {})
    }, 400)
  }, [])

  useEffect(() => {
    let cancelled = false

    async function initHistory() {
      try {
        let loaded = await fetchSessionsFromApi()
        if (loaded.length === 0) {
          const local = loadSessions()
          if (local.length > 0) {
            await migrateLocalSessionsToApi(local)
            loaded = sortSessions(local)
          }
        }
        if (cancelled) return

        if (loaded.length === 0) {
          const session = createEmptySession()
          setSessions([session])
          setActiveSessionId(session.id)
          setMessages([])
          scheduleServerSave(session)
        } else {
          setSessions(loaded)
          setActiveSessionId(loaded[0].id)
          setMessages(cloneMessages(loaded[0].messages))
        }
      } catch {
        if (cancelled) return
        const local = loadSessions()
        if (local.length === 0) {
          const session = createEmptySession()
          setSessions([session])
          setActiveSessionId(session.id)
          setMessages([])
        } else {
          setSessions(local)
          setActiveSessionId(local[0].id)
          setMessages(cloneMessages(local[0].messages))
        }
      } finally {
        if (!cancelled) setHistoryReady(true)
      }
    }

    initHistory()
    return () => {
      cancelled = true
      if (saveTimerRef.current) clearTimeout(saveTimerRef.current)
    }
  }, [scheduleServerSave])

  const persistCurrentSession = useCallback((msgs) => {
    if (!activeSessionId) return
    setSessions(prev => {
      const existing = prev.find(s => s.id === activeSessionId)
      const session = buildSessionRecord(existing, activeSessionId, msgs)
      scheduleServerSave(session)
      return upsertSession(prev, session)
    })
  }, [activeSessionId, scheduleServerSave])

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  useEffect(() => {
    const ta = textareaRef.current
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = Math.min(ta.scrollHeight, 140) + 'px'
  }, [input])

  useEffect(() => {
    if (!historyReady || loading || skipNextPersistRef.current) {
      skipNextPersistRef.current = false
      return
    }
    persistCurrentSession(messages)
  }, [messages, loading, historyReady, persistCurrentSession])

  const showToast = useCallback((msg, type = 'success') => {
    setToast({ message: msg, type })
  }, [])

  const handleStatusRefresh = useCallback(() => {
    setStatusRefresh(n => n + 1)
  }, [])

  const handleSourceSelect = useCallback((source) => {
    setSelectedSource(source)
    setSelectedSourceKey(sourceKey(source))
  }, [])

  const handleClearDocument = useCallback(() => {
    setSelectedSource(null)
    setSelectedSourceKey(null)
  }, [])

  const handleSelectSession = useCallback((sessionId) => {
    if (loading || sessionId === activeSessionId) return

    const nextSessions = flushSession(sessions, activeSessionId, messages)
    const target = nextSessions.find(s => s.id === sessionId)
    if (!target) return

    const active = nextSessions.find(s => s.id === activeSessionId)
    if (active && !messagesEqual(active.messages, messages)) {
      scheduleServerSave(active)
    }

    skipNextPersistRef.current = true
    setSessions(nextSessions)
    setActiveSessionId(sessionId)
    setMessages(cloneMessages(target.messages))
    handleClearDocument()
  }, [loading, activeSessionId, sessions, messages, handleClearDocument, scheduleServerSave])

  const handleNewChat = useCallback(() => {
    if (loading) return

    const nextSessions = flushSession(sessions, activeSessionId, messages)
    const active = nextSessions.find(s => s.id === activeSessionId)
    if (active && !messagesEqual(active.messages, messages)) {
      scheduleServerSave(active)
    }

    const empty = nextSessions.find(s => s.messages.length === 0)

    skipNextPersistRef.current = true
    if (empty) {
      setSessions(nextSessions)
      setActiveSessionId(empty.id)
      setMessages([])
    } else {
      const session = createEmptySession()
      const updated = upsertSession(nextSessions, session)
      setSessions(updated)
      setActiveSessionId(session.id)
      setMessages([])
      scheduleServerSave(session)
    }
    handleClearDocument()
  }, [loading, sessions, activeSessionId, messages, handleClearDocument, scheduleServerSave])

  const handleDeleteSession = useCallback((sessionId) => {
    if (loading) return
    const next = removeSession(sessions, sessionId)
    deleteSessionFromApi(sessionId).catch(() => {})

    if (sessionId === activeSessionId) {
      if (next.length === 0) {
        const session = createEmptySession()
        skipNextPersistRef.current = true
        setSessions([session])
        setActiveSessionId(session.id)
        setMessages([])
        scheduleServerSave(session)
      } else {
        skipNextPersistRef.current = true
        setSessions(next)
        setActiveSessionId(next[0].id)
        setMessages(cloneMessages(next[0].messages))
      }
      handleClearDocument()
    } else {
      setSessions(next)
    }
  }, [loading, sessions, activeSessionId, handleClearDocument, scheduleServerSave])

  const stopAsking = useCallback(() => {
    chatAbortRef.current?.abort()
  }, [])

  async function sendMessage(question) {
    const q = (question || input).trim()
    if (!q || loading) return

    const langError = getEnglishValidationError(q)
    if (langError) {
      showToast(langError, 'error')
      return
    }

    chatAbortRef.current?.abort()
    const abortController = new AbortController()
    chatAbortRef.current = abortController

    setInput('')
    setMessages(prev => [
      ...prev,
      { id: Date.now(), role: 'user', content: q },
      { id: Date.now() + 1, role: 'assistant', content: '', loading: true, sources: [] },
    ])
    setLoading(true)

    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: q, stream: false }),
        signal: abortController.signal,
      })

      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || err.error || `HTTP ${res.status}`)
      }

      const data = await res.json()

      setMessages(prev => {
        const updated = [...prev]
        const last = updated[updated.length - 1]
        updated[updated.length - 1] = {
          ...last,
          content: data.answer,
          sources: data.sources || [],
          loading: false,
        }
        return updated
      })
    } catch (err) {
      if (err.name === 'AbortError') {
        setMessages(prev => {
          const updated = [...prev]
          const last = updated[updated.length - 1]
          if (!last || last.role !== 'assistant') return prev
          updated[updated.length - 1] = {
            ...last,
            content: '⏹ Response stopped.',
            sources: [],
            loading: false,
            stopped: true,
          }
          return updated
        })
      } else {
        setMessages(prev => {
          const updated = [...prev]
          updated[updated.length - 1] = {
            ...updated[updated.length - 1],
            content: `❌ Error: ${err.message}`,
            sources: [],
            loading: false,
          }
          return updated
        })
      }
    } finally {
      if (chatAbortRef.current === abortController) {
        chatAbortRef.current = null
      }
      setLoading(false)
    }
  }

  function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  if (!historyReady) {
    return (
      <div className="app">
        <header className="header">
          <div className="header-title">
            <span className="icon">🧠</span>
            <div>Biosafety &amp; Company Knowledge Assistant</div>
          </div>
        </header>
        <div className="main-layout" style={{ alignItems: 'center', justifyContent: 'center' }}>
          <p style={{ color: 'var(--text-muted)' }}>Loading chat history…</p>
        </div>
      </div>
    )
  }

  return (
    <div className="app">
      <header className="header">
        <div>
          <div className="header-title">
            <span className="icon">🧠</span>
            <div>
              Biosafety &amp; Company Knowledge Assistant
              <div className="header-subtitle">
                English only · Answers strictly from your indexed documents · No hallucination
              </div>
            </div>
          </div>
        </div>

        <div className="header-actions">
          <ReindexButton
            onToast={showToast}
            onStatusRefresh={handleStatusRefresh}
          />
        </div>
      </header>

      <div className="main-layout">
        <ChatHistorySidebar
          sessions={sessions}
          activeSessionId={activeSessionId}
          onSelectSession={handleSelectSession}
          onNewChat={handleNewChat}
          onDeleteSession={handleDeleteSession}
          disabled={loading}
        />

        <div className="chat-column">
          <main className="chat-area">
            {messages.length === 0 ? (
              <div className="empty-state">
                <div className="big-icon">🧠</div>
                <h2>Biosafety &amp; Company Knowledge Assistant</h2>
                <p>
                  Ask any question in English about Biosafety documentation.
                  Answers are grounded exclusively in the indexed files.
                </p>
                <div className="empty-hints">
                  {HINT_QUESTIONS.map((q, i) => (
                    <span
                      key={i}
                      className="hint-chip"
                      onClick={() => sendMessage(q)}
                    >
                      {q}
                    </span>
                  ))}
                </div>
              </div>
            ) : (
              messages.map(msg => (
                <ChatMessage
                  key={msg.id}
                  message={msg}
                  selectedSourceKey={selectedSourceKey}
                  onSourceSelect={handleSourceSelect}
                />
              ))
            )}
            <div ref={chatEndRef} />
          </main>

          <div className="input-bar">
            <textarea
              ref={textareaRef}
              rows={1}
              value={input}
              onChange={e => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={
                loading
                  ? 'Generating answer… click Stop to cancel'
                  : 'Ask a question in English… (Enter to send, Shift+Enter for new line)'
              }
              disabled={loading}
            />
            {loading ? (
              <button
                className="send-btn stop-ask-btn"
                onClick={stopAsking}
                title="Stop generating answer"
              >
                ⏹
              </button>
            ) : (
              <button
                className="send-btn"
                onClick={() => sendMessage()}
                disabled={!input.trim()}
                title="Send (Enter)"
              >
                ➤
              </button>
            )}
          </div>
        </div>

        <RightSidebar
          refreshTrigger={statusRefresh}
          selectedSource={selectedSource}
          onClearDocument={handleClearDocument}
          onStatusRefresh={handleStatusRefresh}
        />
      </div>

      {toast && (
        <Toast
          message={toast.message}
          type={toast.type}
          onHide={() => setToast(null)}
        />
      )}
    </div>
  )
}
