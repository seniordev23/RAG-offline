import React, { useEffect, useState, useCallback } from 'react'
import IndexErrorsPanel from './IndexErrorsPanel.jsx'
import DocumentViewer from './DocumentViewer.jsx'

/**
 * RightSidebar — indexing status, errors, and document preview.
 */
export default function RightSidebar({
  refreshTrigger,
  selectedSource,
  onClearDocument,
}) {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState(false)
  const [errorsOpen, setErrorsOpen] = useState(false)

  const fetchStatus = useCallback(async () => {
    try {
      const res = await fetch('/api/status')
      if (!res.ok) throw new Error('bad response')
      const data = await res.json()
      setStatus(data)
      setError(false)
    } catch {
      setError(true)
    }
  }, [])

  useEffect(() => {
    fetchStatus()
    const interval = setInterval(fetchStatus, 15000)
    return () => clearInterval(interval)
  }, [fetchStatus])

  useEffect(() => {
    if (refreshTrigger) fetchStatus()
  }, [refreshTrigger, fetchStatus])

  const errorFiles = status?.indexing?.error_files ?? 0

  return (
    <aside className="right-sidebar">
      <section className="sidebar-section sidebar-status">
        <h3 className="sidebar-title">Indexing Status</h3>

        {error && (
          <div className="sidebar-status-row">
            <span className="status-dot error" />
            <span>API offline</span>
          </div>
        )}

        {!error && !status && (
          <div className="sidebar-status-row">
            <span className="status-dot loading" />
            <span>Connecting…</span>
          </div>
        )}

        {!error && status && (
          <div className="sidebar-status-grid">
            <div className="sidebar-stat">
              <span className={`status-dot ${status.api === 'ok' ? 'ok' : 'error'}`} />
              <span className="sidebar-stat-label">API</span>
              <span className="sidebar-stat-value">{status.api === 'ok' ? 'Online' : 'Error'}</span>
            </div>

            <div className="sidebar-stat">
              <span className={`status-dot ${!status.qdrant?.error ? 'ok' : 'error'}`} />
              <span className="sidebar-stat-label">Qdrant</span>
              <span className="sidebar-stat-value">
                {!status.qdrant?.error
                  ? `${(status.qdrant?.points_count ?? status.qdrant?.vectors_count ?? 0).toLocaleString()} vectors`
                  : 'Offline'}
              </span>
            </div>

            <div className="sidebar-stat">
              <span className="status-dot ok" />
              <span className="sidebar-stat-label">Indexed</span>
              <span className="sidebar-stat-value">
                {(status.indexing?.ok_files ?? 0).toLocaleString()} files
                {(status.indexing?.total_chunks ?? 0) > 0 &&
                  ` · ${(status.indexing.total_chunks).toLocaleString()} chunks`}
              </span>
            </div>

            {status.indexing_running && (
              <div className="sidebar-indexing-active">
                <span className="spin">⟳</span> Indexing in progress…
              </div>
            )}

            {errorFiles > 0 && (
              <button
                type="button"
                className={`sidebar-errors-toggle${errorsOpen ? ' open' : ''}`}
                onClick={() => setErrorsOpen(o => !o)}
              >
                ⚠ {errorFiles} indexing error{errorFiles !== 1 ? 's' : ''} {errorsOpen ? '▾' : '▸'}
              </button>
            )}
          </div>
        )}

        <IndexErrorsPanel open={errorsOpen} refreshTrigger={refreshTrigger} variant="sidebar" />
      </section>

      <section className="sidebar-section sidebar-document">
        <div className="sidebar-doc-header">
          <h3 className="sidebar-title">Document Preview</h3>
          {selectedSource && (
            <button
              type="button"
              className="sidebar-clear-btn"
              onClick={onClearDocument}
              title="Close preview"
            >
              ✕
            </button>
          )}
        </div>
        <DocumentViewer source={selectedSource} />
      </section>
    </aside>
  )
}
