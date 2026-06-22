import React, { useState } from 'react'

/**
 * ReindexButton — triggers the /api/reindex endpoint.
 * Shows a spinner while running and a toast confirmation.
 */
export default function ReindexButton({ onToast, onStatusRefresh }) {
  const [running, setRunning] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)

  async function triggerReindex(forceAll = false) {
    setRunning(true)
    setShowConfirm(false)
    try {
      const res = await fetch('/api/reindex', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ force_all: forceAll }),
      })
      const data = await res.json()
      if (data.status === 'started') {
        onToast?.('✅ ' + data.message, 'success')
        // Poll status until indexing finishes
        const poll = setInterval(async () => {
          try {
            const sr = await fetch('/api/status')
            const sd = await sr.json()
            if (!sd.indexing_running) {
              clearInterval(poll)
              setRunning(false)
              onStatusRefresh?.()
              onToast?.('✅ Indexing complete!', 'success')
            }
          } catch {
            clearInterval(poll)
            setRunning(false)
          }
        }, 3000)
      } else if (data.status === 'already_running') {
        onToast?.('⏳ ' + data.message, 'success')
        setRunning(false)
      } else {
        onToast?.('ℹ️ ' + data.message, 'success')
        setRunning(false)
      }
    } catch (err) {
      onToast?.('❌ Re-index failed: ' + err.message, 'error')
      setRunning(false)
    }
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
      className={`reindex-btn${running ? ' running' : ''}`}
      onClick={() => setShowConfirm(true)}
      disabled={running}
      title="Scan docs folder and index new or changed files"
    >
      {running
        ? <><span className="spin">⟳</span> Indexing…</>
        : <><span>⟳</span> Re-index docs</>
      }
    </button>
  )
}
