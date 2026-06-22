import React, { useEffect, useState, useCallback, useRef } from 'react'
import IndexErrorsPanel from './IndexErrorsPanel.jsx'
import DocumentViewer from './DocumentViewer.jsx'

/**
 * RightSidebar — indexing status, errors, and document preview.
 */
export default function RightSidebar({
  refreshTrigger,
  selectedSource,
  onClearDocument,
  onStatusRefresh,
}) {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState(false)
  const [errorsOpen, setErrorsOpen] = useState(false)
  const [stopping, setStopping] = useState(false)
  const wasRunningRef = useRef(false)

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
    const ms = status?.indexing_running ? 2000 : 15000
    const interval = setInterval(fetchStatus, ms)
    return () => clearInterval(interval)
  }, [fetchStatus, status?.indexing_running])

  useEffect(() => {
    if (refreshTrigger) fetchStatus()
  }, [refreshTrigger, fetchStatus])

  useEffect(() => {
    const running = status?.indexing_running
    if (wasRunningRef.current && !running) {
      onStatusRefresh?.()
    }
    wasRunningRef.current = !!running
  }, [status?.indexing_running, onStatusRefresh])

  const errorFiles = status?.indexing?.error_files ?? 0
  const indexingRunning = status?.indexing_running
  const cancelRequested = status?.indexing_cancel_requested
  const progress = status?.indexing?.progress

  async function stopIndexing() {
    setStopping(true)
    try {
      await fetch('/api/reindex/stop', { method: 'POST' })
      fetchStatus()
    } finally {
      setStopping(false)
    }
  }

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

            {indexingRunning && (
              <div className="sidebar-indexing-active">
                <div className="sidebar-indexing-row">
                  <span><span className="spin">⟳</span> {cancelRequested ? 'Stopping…' : 'Indexing in progress…'}</span>
                  <button
                    type="button"
                    className="sidebar-stop-btn"
                    onClick={stopIndexing}
                    disabled={stopping || cancelRequested}
                    title="Stop after the current file"
                  >
                    ⏹ Stop
                  </button>
                </div>
                {progress?.total > 0 && (
                  <div className="sidebar-indexing-progress">
                    {progress.processed} / {progress.total} files
                    {progress.current_file && (
                      <span className="sidebar-indexing-file"> · {progress.current_file}</span>
                    )}
                  </div>
                )}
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
