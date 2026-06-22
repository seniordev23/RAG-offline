import React, { useMemo } from 'react'
import { buildDocumentUrl, isPdfSource } from '../utils/documents.js'

/**
 * DocumentViewer — shows PDF in an iframe, or snippet for non-PDF sources.
 */
export default function DocumentViewer({ source }) {
  const docUrl = useMemo(
    () => (source ? buildDocumentUrl(source) : null),
    [source],
  )

  if (!source) {
    return (
      <div className="document-viewer-empty">
        <span className="document-viewer-icon">📄</span>
        <p>Click a source reference in the chat to preview the document here.</p>
      </div>
    )
  }

  const pdf = isPdfSource(source)
  const pageLabel = source.page_number
    ? `Page ${source.page_number}`
    : `Chunk ${source.chunk_index + 1} of ${source.total_chunks}`

  return (
    <div className="document-viewer">
      <div className="document-viewer-meta">
        <div className="document-viewer-filename">{source.filename}</div>
        <div className="document-viewer-location">{pageLabel}</div>
      </div>

      {pdf ? (
        <iframe
          key={docUrl}
          className="document-viewer-frame"
          src={docUrl}
          title={`Preview: ${source.filename}`}
        />
      ) : (
        <div className="document-viewer-fallback">
          <p>Preview is available for PDF files. This file type cannot be embedded.</p>
          <a className="document-viewer-download" href={docUrl} target="_blank" rel="noopener noreferrer">
            Open {source.filename}
          </a>
          {source.snippet && (
            <blockquote className="document-viewer-snippet">"{source.snippet}"</blockquote>
          )}
        </div>
      )}
    </div>
  )
}
