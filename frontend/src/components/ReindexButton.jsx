import React, { useState, useRef, useCallback, useEffect } from 'react'

/**
 * ReindexButton — start/stop document indexing via the API.
 */
export default function ReindexButton({ onToast, onStatusRefresh }) {
  const [running, setRunning] = useState(false)
  const [stopping, setStopping] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const pollRef = useRef(null)

  const stopPolling = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
  }, [])

  const startPolling = useCallback(() => {
    stopPolling()
    pollRef.current = setInterval(async () => {
      try {
        const sr = await fetch('/api/status')
        const sd = await sr.json()
        if (!sd.indexing_running) {
          stopPolling()
          setRunning(false)
          setStopping(false)
          onStatusRefresh?.()
          const cancelled = sd.indexing?.last_result?.cancelled
          onToast?.(
            cancelled ? '⏹ Indexing stopped.' : '✅ Indexing complete!',
            cancelled ? 'success' : 'success',
          )
        }
      } catch {
        stopPolling()
        setRunning(false)
        setStopping(false)
      }
    }, 2000)
  }, [stopPolling, onStatusRefresh, onToast])

  useEffect(() => {
    let cancelled = false
    fetch('/api/status')
      .then(r => r.json())
      .then(sd => {
        if (!cancelled && sd.indexing_running) {
          setRunning(true)
          startPolling()
        }
      })
      .catch(() => {})
    return () => {
      cancelled = true
      stopPolling()
    }
  }, [startPolling, stopPolling])

  async function triggerReindex(forceAll = false) {
    setRunning(true)
    setStopping(false)
    setShowConfirm(false)
    try {
      const res = await fetch('/api/reindex', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ force_all: forceAll }),
      })
      const data = await res.json()
      if (data.status === 'started' || data.status === 'already_running') {
        onToast?.('✅ ' + data.message, 'success')
        startPolling()
      } else {
        onToast?.('ℹ️ ' + data.message, 'success')
        setRunning(false)
      }
    } catch (err) {
      onToast?.('❌ Re-index failed: ' + err.message, 'error')
      setRunning(false)
    }
  }

  async function stopIndexing() {
    setStopping(true)
    try {
      const res = await fetch('/api/reindex/stop', { method: 'POST' })
      const data = await res.json()
      onToast?.(
        data.status === 'stopping' || data.status === 'already_requested'
          ? '⏹ ' + data.message
          : 'ℹ️ ' + data.message,
        'success',
      )
      if (data.status === 'not_running') {
        setRunning(false)
        setStopping(false)
      }
    } catch (err) {
      onToast?.('❌ Stop failed: ' + err.message, 'error')
      setStopping(false)
    }
  }

  if (running) {
    return (
      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
        <button
          className="reindex-btn running"
          disabled
          title="Indexing in progress"
        >
          <span className="spin">⟳</span> Indexing…
        </button>
        <button
          className="reindex-btn stop-btn"
          onClick={stopIndexing}
          disabled={stopping}
          title="Stop indexing after the current file"
        >
          {stopping ? 'Stopping…' : '⏹ Stop'}
        </button>
      </div>
    )
  }

  if (showConfirm) {
    return (
      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
        <span style={{ fontSize: '0.78rem', color: 'var(--text-dim)' }}>Re-index:</span>
        <button
          className="reindex-btn"
          onClick={() => triggerReindex(false)}
          title="Index only new/changed files"
        >
          ➕ New files only
        </button>
        <button
          className="reindex-btn"
          onClick={() => triggerReindex(true)}
          title="Re-index all files from scratch"
        >
          🔄 All files
        </button>
        <button
          className="reindex-btn"
          onClick={() => setShowConfirm(false)}
        >
          ✕
        </button>
      </div>
    )
  }

  return (
    <button
      className="reindex-btn"
      onClick={() => setShowConfirm(true)}
      title="Scan docs folder and index new or changed files"
    >
      <span>⟳</span> Re-index docs
    </button>
  )
}
