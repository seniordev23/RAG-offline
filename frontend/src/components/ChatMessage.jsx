import React, { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import SourceCard from './SourceCard.jsx'
import { sourceKey } from '../utils/documents.js'

/**
 * ChatMessage — renders one chat bubble (user or assistant).
 * For assistant messages, also renders the collapsible sources panel.
 */
export default function ChatMessage({ message, selectedSourceKey, onSourceSelect }) {
  const { role, content, sources, loading } = message
  const [showSources, setShowSources] = useState(false)

  const isUser = role === 'user'

  return (
    <div className={`message ${role}`}>
      <div className="avatar">
        {isUser ? '👤' : '🧠'}
      </div>

      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="bubble" dir="auto">
          {loading ? (
            <div className="typing-dots">
              <span /><span /><span />
            </div>
          ) : isUser ? (
            <span style={{ whiteSpace: 'pre-wrap' }}>{content}</span>
          ) : (
            <ReactMarkdown remarkPlugins={[remarkGfm]}>
              {content}
            </ReactMarkdown>
          )}
        </div>

        {/* Sources panel — only for assistant messages that have sources */}
        {!loading && !isUser && sources && sources.length > 0 && (
          <div className="sources-panel">
            <div
              className="sources-header"
              onClick={() => setShowSources(s => !s)}
            >
              <span>{showSources ? '▾' : '▸'}</span>
              <span>
                {sources.length} source{sources.length !== 1 ? 's' : ''} referenced
              </span>
              <span style={{ marginLeft: 'auto', fontSize: '0.72rem' }}>
                {showSources ? 'hide' : 'show'}
              </span>
            </div>

            {showSources && (
              <div className="sources-list">
                {sources.map((src, i) => (
                  <SourceCard
                    key={sourceKey(src)}
                    source={src}
                    index={i + 1}
                    selected={selectedSourceKey === sourceKey(src)}
                    onSelect={onSourceSelect}
                  />
                ))}
              </div>
            )}
          </div>
        )}

        {/* "not found" indicator */}
        {!loading && !isUser && (!sources || sources.length === 0) && (
          <div style={{
            marginTop: 6, fontSize: '0.72rem', color: 'var(--text-dim)',
            display: 'flex', alignItems: 'center', gap: 4
          }}>
            <span>⚠️</span>
            <span>No matching documents found in index</span>
          </div>
        )}
      </div>
    </div>
  )
}
