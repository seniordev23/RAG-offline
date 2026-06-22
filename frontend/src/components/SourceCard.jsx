import React from 'react'

/**
 * SourceCard — displays one document source reference (clickable).
 */
export default function SourceCard({ source, index, selected, onSelect }) {
  const scorePercent = Math.round(source.score * 100)
  const scoreColor =
    source.score >= 0.7 ? 'var(--green)' :
    source.score >= 0.5 ? 'var(--yellow)' :
    'var(--text-dim)'

  const locationLabel = source.page_number
    ? `📖 Page ${source.page_number}`
    : `Chunk ${source.chunk_index + 1} of ${source.total_chunks}`

  return (
    <div
      className={`source-card${selected ? ' selected' : ''}`}
      role="button"
      tabIndex={0}
      onClick={() => onSelect?.(source)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          onSelect?.(source)
        }
      }}
      title="Click to preview in the right panel"
    >
      <div className="source-card-header">
        <span className="source-filename">
          📄 [{index}] {source.filename}
        </span>
        <span className="source-score" style={{ color: scoreColor }}>
          {scorePercent}% match
        </span>
      </div>

      <div className="source-meta">
        {locationLabel}
        {source.source !== source.filename && (
          <span style={{ marginLeft: 8, opacity: 0.6 }}>
            · {source.source}
          </span>
        )}
      </div>

      {source.snippet && (
        <div className="source-snippet">
          "{source.snippet}"
        </div>
      )}

      {selected && (
        <div className="source-selected-hint">Viewing in preview panel →</div>
      )}
    </div>
  )
}
