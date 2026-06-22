import React from 'react'

/**
 * SourceCard — displays one document source reference.
 */
export default function SourceCard({ source, index }) {
  const scorePercent = Math.round(source.score * 100)
  const scoreColor =
    source.score >= 0.7 ? 'var(--green)' :
    source.score >= 0.5 ? 'var(--yellow)' :
    'var(--text-dim)'

  // Show page number for PDFs, otherwise fall back to chunk position
  const locationLabel = source.page_number
    ? `📖 Page ${source.page_number}`
    : `Chunk ${source.chunk_index + 1} of ${source.total_chunks}`

  return (
    <div className="source-card">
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
    </div>
  )
}
