import React, { useEffect, useState, useCallback } from 'react'

/**
 * StatusBar — polls /api/status every 15s and shows connection + index stats.
 */
export default function StatusBar({ refreshTrigger }) {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState(false)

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

  // Fetch on mount and every 15 seconds
  useEffect(() => {
    fetchStatus()
    const interval = setInterval(fetchStatus, 15000)
    return () => clearInterval(interval)
  }, [fetchStatus])

  // Re-fetch when parent triggers a refresh (e.g., after reindex)
  useEffect(() => {
    if (refreshTrigger) fetchStatus()
  }, [refreshTrigger, fetchStatus])

  if (error) {
    return (
      <div className="status-bar">
        <span><span className="status-dot error" />API offline</span>
        <span>Make sure the backend is running: <code>uvicorn backend.main:app --port 8000</code></span>
      </div>
    )
  }

  if (!status) {
    return (
      <div className="status-bar">
        <span><span className="status-dot loading" />Connecting…</span>
      </div>
    )
  }

  const qdrantOk = !status.qdrant?.error
  const totalFiles = status.indexing?.total_files ?? 0
  const totalChunks = status.indexing?.total_chunks ?? 0
  const indexingRunning = status.indexing_running

  return (
    <div className="status-bar">
      <span>
        <span className={`status-dot ${status.api === 'ok' ? 'ok' : 'error'}`} />
        API {status.api === 'ok' ? 'online' : 'error'}
      </span>

      <span>
        <span className={`status-dot ${qdrantOk ? 'ok' : 'error'}`} />
        Qdrant {qdrantOk ? `${(status.qdrant.vectors_count ?? 0).toLocaleString()} vectors` : 'offline'}
      </span>

      <span>
        📄 {totalFiles.toLocaleString()} files indexed
        {totalChunks > 0 && ` · ${totalChunks.toLocaleString()} chunks`}
      </span>

      {indexingRunning && (
        <span style={{ color: 'var(--yellow)' }}>
          <span className="spin" style={{ display: 'inline-block' }}>⟳</span> Indexing in progress…
        </span>
      )}
    </div>
  )
}
