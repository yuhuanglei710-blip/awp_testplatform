function apiEndpoint(path) {
  const localPage = ['127.0.0.1', 'localhost', '[::1]'].includes(window.location.hostname)
  return (!localPage && path.startsWith('android/') ? 'http://127.0.0.1:8765' : '') + '/api/' + path
}

export async function request(path, data = {}, file) {
  const response = await fetch(apiEndpoint(path), {
    method: 'POST',
    headers: { 'Content-Type': file ? 'application/octet-stream' : 'application/json' },
    body: file ?? JSON.stringify(data),
  })
  const body = await response.text()
  let result
  try {
    result = JSON.parse(body)
  } catch {
    const outdated = response.status === 404 || response.status === 405
    throw new Error(outdated
      ? '当前服务尚未加载此功能，请关闭旧服务并重新运行 start.bat，然后刷新页面。'
      : `接口返回了无法解析的内容（HTTP ${response.status}）。`)
  }
  if (!response.ok) throw new Error(result.error || `请求失败（HTTP ${response.status}）`)
  return result
}

export async function streamRequest(path, data, onEvent, signal) {
  const response = await fetch(apiEndpoint(path), {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data), signal,
  })
  if (!response.ok) {
    const body = await response.text()
    let message
    try { message = JSON.parse(body).error } catch { /* Show a useful HTTP error below. */ }
    throw new Error(message || (response.status === 404 || response.status === 405
      ? '当前服务尚未加载此功能，请重新运行 start.bat 并刷新页面。'
      : `请求失败（HTTP ${response.status}）`))
  }
  if (!response.body) throw new Error('浏览器无法读取实时日志')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let pending = ''
  function consume(line) {
    if (!line.trim()) return
    try { onEvent(JSON.parse(line)) } catch { throw new Error('运行日志响应格式无效') }
  }
  while (true) {
    const { done, value } = await reader.read()
    pending += decoder.decode(value || new Uint8Array(), { stream: !done })
    let newline
    while ((newline = pending.indexOf('\n')) >= 0) {
      consume(pending.slice(0, newline))
      pending = pending.slice(newline + 1)
    }
    if (done) break
  }
  consume(pending)
}

export function download(name, value, type = 'application/json') {
  const url = URL.createObjectURL(new Blob([value], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function webUrl(value) {
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) ? url.href : ''
  } catch {
    return ''
  }
}

export function newLocalId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 15) | 64
  bytes[8] = (bytes[8] & 63) | 128
  const hex = [...bytes].map(byte => byte.toString(16).padStart(2, '0')).join('')
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-')
}

export async function copyText(value) {
  if (navigator.clipboard?.writeText) return navigator.clipboard.writeText(value)
  const input = document.createElement('textarea')
  input.value = value
  input.style.cssText = 'position:fixed;left:-9999px;top:0'
  const focus = document.activeElement
  const dialog = document.querySelector('dialog[open]')
  ;(dialog || document.body).append(input)
  try {
    input.select()
    if (!document.execCommand('copy')) throw new Error('复制失败')
  } finally {
    input.remove()
    focus?.focus()
  }
}