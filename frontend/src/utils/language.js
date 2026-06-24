/**
 * English-only validation for chat questions (client-side guard).
 * Mirrors backend/language.py heuristics without langdetect.
 */

export const ENGLISH_ONLY_MESSAGE =
  'Please ask your question in English only. ' +
  'This assistant accepts English questions and responds in English.'

const NON_ENGLISH_SCRIPT_RE =
  /[\u0370-\u03FF\u0400-\u04FF\u0590-\u05FF\u0600-\u06FF\u0900-\u097F\u0E00-\u0E7F\u1100-\u11FF\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]/

const EN_STOPWORDS = new Set([
  'a', 'an', 'the', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
  'what', 'why', 'how', 'when', 'where', 'who', 'which', 'does', 'do',
  'did', 'can', 'could', 'should', 'would', 'will', 'have', 'has', 'had',
  'of', 'in', 'on', 'at', 'to', 'for', 'with', 'from', 'about', 'and', 'or',
  'not', 'if', 'that', 'this', 'these', 'those', 'it', 'its', 'they', 'their',
  'i', 'me', 'my', 'we', 'our', 'you', 'your', 'he', 'she', 'his', 'her',
])

const MIN_HEURISTIC_ALPHA = 12

function alphaCount(text) {
  let n = 0
  for (const ch of text) {
    if (/[a-zA-Z]/.test(ch)) n += 1
  }
  return n
}

function diacriticRatio(text) {
  const alpha = [...text].filter(ch => /[a-zA-Z]/.test(ch))
  if (alpha.length === 0) return 0
  const diacritics = alpha.filter(ch => ch.charCodeAt(0) > 127).length
  return diacritics / alpha.length
}

function extractWords(text) {
  return (text.toLowerCase().match(/[a-z']+/g) || [])
}

/**
 * @param {string} text
 * @returns {string | null} Error message, or null if acceptable.
 */
export function getEnglishValidationError(text) {
  const stripped = (text || '').trim()
  if (!stripped) return null

  if (NON_ENGLISH_SCRIPT_RE.test(stripped)) {
    return ENGLISH_ONLY_MESSAGE
  }

  if (alphaCount(stripped) < MIN_HEURISTIC_ALPHA) {
    return null
  }

  const words = extractWords(stripped)
  if (words.some(w => EN_STOPWORDS.has(w))) {
    return null
  }

  if (diacriticRatio(stripped) > 0.08) {
    return ENGLISH_ONLY_MESSAGE
  }

  if (words.length >= 4) {
    return ENGLISH_ONLY_MESSAGE
  }

  return null
}
