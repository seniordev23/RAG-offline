// Keep the Korean ranges in sync with language.py.
const KOREAN = /[\u1100-\u11ff\u302e-\u302f\u3131-\u318e\u3200-\u321e\u3260-\u327e\ua960-\ua97c\uac00-\ud7a3\ud7b0-\ud7c6\ud7cb-\ud7fb\uffa0-\uffdc]/u

export function getLanguageValidationError(text) {
  return KOREAN.test(text)
    ? 'Korean is not supported. Please ask in another language.'
    : null
}
