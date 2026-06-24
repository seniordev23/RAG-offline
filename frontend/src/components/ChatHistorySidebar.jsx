import React from 'react'
import { formatSessionDate } from '../utils/chatHistory.js'

/**
 * ChatHistorySidebar — list of past conversations on the left.
 */
export default function ChatHistorySidebar({
  sessions,
  activeSessionId,
  onSelectSession,
  onNewChat,
  onDeleteSession,
  disabled,
}) {
  const visibleSessions = sessions.filter(
    s => s.messages.length > 0 || s.id === activeSessionId,
  )
  // Parent already sorts by createdAt; keep stable order here too.
  const sortedSessions = [...visibleSessions].sort(
    (a, b) => new Date(b.createdAt) - new Date(a.createdAt),
  )

  return (
    <aside className="left-sidebar">
      <div className="history-header">
        <h3 className="sidebar-title">Chat History</h3>
        <button
          type="button"
          className="new-chat-btn"
          onClick={onNewChat}
          disabled={disabled}
          title="Start a new conversation"
        >
          + New
        </button>
      </div>

      <div className="history-list">
        {sortedSessions.length === 0 ? (
          <p className="history-empty">No conversations yet. Ask a question to begin.</p>
        ) : (
          sortedSessions.map(session => (
            <div
              key={session.id}
              className={`history-item${session.id === activeSessionId ? ' active' : ''}`}
            >
              <button
                type="button"
                className="history-item-btn"
                onClick={() => onSelectSession(session.id)}
                disabled={disabled}
                title={session.title}
              >
                <span className="history-item-title">{session.title}</span>
                <span className="history-item-date">
                  {formatSessionDate(session.createdAt ?? session.updatedAt)}
                </span>
              </button>
              <button
                type="button"
                className="history-delete-btn"
                onClick={(e) => {
                  e.stopPropagation()
                  onDeleteSession(session.id)
                }}
                disabled={disabled}
                title="Delete conversation"
                aria-label="Delete conversation"
              >
                🗑
              </button>
            </div>
          ))
        )}
      </div>
    </aside>
  )
}
