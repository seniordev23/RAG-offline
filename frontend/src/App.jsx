import React, { useState, useRef, useEffect, useCallback } from 'react'
import ChatMessage from './components/ChatMessage.jsx'
import ReindexButton from './components/ReindexButton.jsx'
import StatusBar from './components/StatusBar.jsx'
import IndexErrorsPanel from './components/IndexErrorsPanel.jsx'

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

export default function App() {
  const [messages, setMessages]           = useState([])
  const [input, setInput]                 = useState('')
  const [loading, setLoading]             = useState(false)
  const [toast, setToast]                 = useState(null)
  const [statusRefresh, setStatusRefresh] = useState(0)
  const [errorsOpen, setErrorsOpen]         = useState(false)

  const chatEndRef  = useRef(null)
  const textareaRef = useRef(null)

  // Auto-scroll to bottom on new messages
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // Auto-resize textarea
  useEffect(() => {
    const ta = textareaRef.current
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = Math.min(ta.scrollHeight, 140) + 'px'
  }, [input])

  const showToast = useCallback((msg, type = 'success') => {
    setToast({ message: msg, type })
  }, [])

  const handleStatusRefresh = useCallback(() => {
    setStatusRefresh(n => n + 1)
  }, [])

  async function sendMessage(question) {
    const q = (question || input).trim()
    if (!q || loading) return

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
      })

      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || `HTTP ${res.status}`)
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
    } finally {
      setLoading(false)
    }
  }

  function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  function clearChat() {
    setMessages([])
  }

  return (
    <div className="app">
      {/* ── Header ───────────────────────────────────────────────── */}
      <header className="header">
        <div>
          <div className="header-title">
            <span className="icon">🧠</span>
            <div>
              Biosafety &amp; Company Knowledge Assistant
              <div className="header-subtitle">
                Answers strictly from your indexed documents · No hallucination
              </div>
            </div>
          </div>
        </div>

        <div className="header-actions">
          <ReindexButton
            onToast={showToast}
            onStatusRefresh={handleStatusRefresh}
          />
          {messages.length > 0 && (
            <button
              className="reindex-btn"
              onClick={clearChat}
              title="Clear conversation"
            >
              🗑 Clear
            </button>
          )}
        </div>
      </header>

      {/* ── Status bar ───────────────────────────────────────────── */}
      <StatusBar
        refreshTrigger={statusRefresh}
        errorsOpen={errorsOpen}
        onToggleErrors={() => setErrorsOpen(o => !o)}
      />
      <IndexErrorsPanel open={errorsOpen} refreshTrigger={statusRefresh} />

      {/* ── Chat area ────────────────────────────────────────────── */}
      <main className="chat-area">
        {messages.length === 0 ? (
          <div className="empty-state">
            <div className="big-icon">🧠</div>
            <h2>Biosafety &amp; Company Knowledge Assistant</h2>
            <p>
              Ask any question about Biosafety documentation.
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
            <ChatMessage key={msg.id} message={msg} />
          ))
        )}
        <div ref={chatEndRef} />
      </main>

      {/* ── Input bar ────────────────────────────────────────────── */}
      <div className="input-bar">
        <textarea
          ref={textareaRef}
          rows={1}
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask a question about your documents… (Enter to send, Shift+Enter for new line)"
          disabled={loading}
        />
        <button
          className="send-btn"
          onClick={() => sendMessage()}
          disabled={loading || !input.trim()}
          title="Send (Enter)"
        >
          {loading ? <span className="spin">⟳</span> : '➤'}
        </button>
      </div>

      {/* ── Toast notification ───────────────────────────────────── */}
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
