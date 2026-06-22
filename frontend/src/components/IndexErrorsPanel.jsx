import React, { useEffect, useState, useCallback } from 'react'

/**
 * IndexErrorsPanel — lists files that failed indexing with error_message.
 */
export default function IndexErrorsPanel({ open, refreshTrigger, variant = 'inline' }) {
  const [errors, setErrors] = useState([])
  const [loading, setLoading] = useState(false)

  const fetchErrors = useCallback(async () => {
    setLoading(true)
    try {
      const res = await fetch('/api/sources?status=error')
      if (!res.ok) throw new Error('bad response')
      const data = await res.json()
      setErrors(data.files || [])
    } catch {
      setErrors([])
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (open) fetchErrors()
  }, [open, fetchErrors])

  useEffect(() => {
    if (refreshTrigger) fetchErrors()
  }, [refreshTrigger, fetchErrors])

  if (!open) return null

  return (
    <div className={`index-errors-panel${variant === 'sidebar' ? ' sidebar-variant' : ''}`}>
      <div className="index-errors-header">
        <span>Indexing failures</span>
        <span className="index-errors-count">
          {loading ? 'Loading…' : `${errors.length} file${errors.length !== 1 ? 's' : ''}`}
        </span>
      </div>

      {errors.length === 0 && !loading ? (
        <p className="index-errors-empty">No indexing errors recorded.</p>
      ) : (
        <ul className="index-errors-list">
          {errors.map((file) => (
            <li key={file.filepath} className="index-errors-row">
              <div className="index-errors-file">{file.filepath}</div>
              <div className="index-errors-meta">
                {file.indexed_at && <span>{file.indexed_at}</span>}
              </div>
              <div className="index-errors-message">
                {file.error_message || '(no error message — re-index to capture)'}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
