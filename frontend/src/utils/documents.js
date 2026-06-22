/**
 * Build a URL to fetch/preview a source document via the API.
 */
export function buildDocumentUrl(source) {
  const encoded = source.source.split('/').map(encodeURIComponent).join('/')
  let url = `/api/documents/${encoded}`

  if (source.page_number) {
    const page = parseInt(String(source.page_number).split('-')[0], 10)
    if (!isNaN(page) && page > 0) {
      url += `#page=${page}`
    }
  }

  return url
}

export function sourceKey(source) {
  return `${source.source}::${source.chunk_index}`
}

export function isPdfSource(source) {
  const name = (source.filename || source.source || '').toLowerCase()
  return name.endsWith('.pdf')
}
