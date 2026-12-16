function decodeBase64Text(value) {
  if (typeof value !== 'string') return null
  const encoded = value.trim().replace(/\s+/g, '').replace(/-/g, '+').replace(/_/g, '/')
  if (encoded.length < 4 || encoded.length % 4 === 1 || !/^[A-Za-z0-9+/]+={0,2}$/.test(encoded)) return null
  try {
    const binary = atob(encoded)
    const bytes = Uint8Array.from(binary, character => character.charCodeAt(0))
    const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
    return /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(text) ? null : text
  } catch {
    return null
  }
}

export function parseApiResponse(input) {
  let response
  try {
    response = JSON.parse(input)
  } catch {
    throw new Error('请输入有效的 JSON 响应。')
  }
  if (!response || Array.isArray(response) || typeof response !== 'object') {
    throw new Error('接口响应需要是 JSON 对象。')
  }

  const decoded = { ...response }
  const fields = []
  for (const field of ['data', 'msg']) {
    const text = decodeBase64Text(response[field])
    if (text === null) continue
    fields.push(field)
    if (field === 'data') {
      try {
        decoded.data = JSON.parse(text)
      } catch {
        decoded.data = text
      }
    } else {
      decoded.msg = text
    }
  }
  return { decoded, fields }
}
