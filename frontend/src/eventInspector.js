const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value)
const isFilled = value => value !== null && value !== '' && !(Array.isArray(value) && value.length === 0)

export function parseFieldRule(token) {
  const separator = token.indexOf('=')
  const name = (separator < 0 ? token : token.slice(0, separator)).trim()
  if (!/^[A-Za-z0-9_.\[\]-]+$/.test(name)) throw new Error(`参数名“${name}”无效。`)
  if (separator < 0) return { name, hasValue: false, expectedValue: '', expectedValues: [] }
  const expectedValues = [...new Set(token.slice(separator + 1).split('|').map(value => {
    const trimmed = value.trim()
    return /^(["']).*\1$/.test(trimmed) ? trimmed.slice(1, -1) : trimmed
  }))]
  if (expectedValues.some(value => !value)) throw new Error(`参数“${name}”的固定值不能为空。`)
  return { name, hasValue: true, expectedValue: expectedValues.join('|'), expectedValues }
}

export function parseEventSpec(text) {
  const entries = new Map()
  for (const [index, raw] of String(text || '').split(/\r?\n/).entries()) {
    const line = raw.trim()
    if (!line || line.startsWith('#')) continue
    const separator = line.match(/^([^:：\t|]+)\s*[:：\t|]\s*(.*)$/)
    const name = (separator ? separator[1] : line).trim()
    if (!/^[A-Za-z0-9_.-]+$/.test(name)) throw new Error(`核对清单第 ${index + 1} 行的埋点名无效。`)
    const fields = separator ? separator[2].split(/[,，]+/).map(field => field.trim()).filter(Boolean) : []
    try { fields.forEach(parseFieldRule) }
    catch (error) { throw new Error(`核对清单第 ${index + 1} 行：${error.message}`) }
    const saved = entries.get(name) || new Set()
    fields.forEach(field => saved.add(field))
    entries.set(name, saved)
  }
  return [...entries].map(([name, fields]) => ({ name, fields: [...fields] }))
}

export function parseExactEventQuery(text) {
  const query = String(text || '').trim()
  if (!query) throw new Error('请输入埋点名和参数固定值。')
  const normalized = query.replace(/^([A-Za-z0-9_.-]+)[ \t]+([A-Za-z0-9_.\[\]-]+\s*=)/, '$1: $2')
  const specs = parseEventSpec(normalized)
  if (specs.length !== 1 || specs[0].fields.length !== 1 || !parseFieldRule(specs[0].fields[0]).hasValue) {
    throw new Error('请按“埋点名: 参数=固定值”输入，例如 n_ad_canshow: item_id=onlinerewards_ShopExitPop。')
  }
  return specs
}

export function importEventSpec(text, filename = '') {
  const source = String(text || '').trim()
  if (!source) throw new Error('埋点清单为空。')
  if (/\.json$/i.test(filename) || /^[\[{]/.test(source)) {
    const data = JSON.parse(source)
    const items = Array.isArray(data) ? data : data.events || data.event_specs || data.specs
    if (!Array.isArray(items)) throw new Error('清单 JSON 需要是数组，或包含 events 数组。')
    return parseEventSpec(items.map(item => {
      if (typeof item === 'string') return item
      const name = item.event || item.type || item.name
      const fields = item.fields || item.properties || item.parameters || []
      return `${name}: ${Array.isArray(fields) ? fields.join(', ') : fields}`
    }).join('\n'))
  }
  if (/\.csv$/i.test(filename)) {
    const lines = source.split(/\r?\n/).filter(Boolean)
    const rows = lines.map(line => line.split(',').map(cell => cell.replace(/^"|"$/g, '').trim()))
    const header = rows[0]?.map(cell => cell.toLowerCase()) || []
    const eventFieldColumns = ['event', 'type', 'name'].includes(header[0]) && header[1] === 'field'
    if (['event', 'type', 'name'].includes(header[0])) rows.shift()
    return parseEventSpec(rows.map(row => `${row[0]}: ${eventFieldColumns ? row[1] || '' : row.slice(1).filter(Boolean).join(', ')}`).join('\n'))
  }
  return parseEventSpec(source)
}

function leafValues(value, prefix = '', depth = 0, output = []) {
  if (depth > 7) return output
  if (isObject(value)) {
    for (const [key, child] of Object.entries(value)) leafValues(child, prefix ? `${prefix}.${key}` : key, depth + 1, output)
  } else if (Array.isArray(value)) {
    value.slice(0, 10).forEach(child => leafValues(child, `${prefix}[]`, depth + 1, output))
  } else if (prefix) output.push({ path: prefix, key: prefix.split('.').at(-1).replace(/\[\]$/, ''), value })
  return output
}

export function createEventSummary(filename = '', specs = []) {
  const checks = Object.fromEntries(specs.map(spec => [spec.name,
    spec.fields.filter(field => field.includes('=')).map(field => ({ token: field, ...parseFieldRule(field) }))]))
  return { filename, files: [], total: 0, skipped: 0, invalid: 0, parseErrors: [], events: {}, checks }
}

export function addEventRecord(summary, record, line, filename = summary.filename) {
  if (!isObject(record)) { summary.skipped++; return }
  const name = [record.type, record.event, record.event_name, record.name].find(value => typeof value === 'string' && value.trim())
  if (!name) { summary.skipped++; return }
  summary.total++
  const event = summary.events[name] ||= { name, count: 0, fileCounts: {}, keys: {}, samples: [], conditions: {}, sameRecordMatches: 0 }
  event.count++
  event.fileCounts[filename] = (event.fileCounts[filename] || 0) + 1
  if (event.samples.length < 6) {
    event.samples.push({ file: filename, line, log_id: record.log_id || '', uid: record.user?.uid || record.uid || '',
      datetime: record.datetime || record.timestamp || '', record })
  }
  const seenKeys = new Set()
  const seenPaths = new Set()
  const filledKeys = new Set()
  const filledPaths = new Set()
  const leaves = leafValues(record)
  for (const leaf of leaves) {
    const key = event.keys[leaf.key] ||= { count: 0, nonEmpty: 0, paths: {} }
    const path = key.paths[leaf.path] ||= { count: 0, nonEmpty: 0, firstFile: filename, firstLine: line, example: leaf.value }
    if (!seenKeys.has(leaf.key)) {
      key.count++
      seenKeys.add(leaf.key)
    }
    if (isFilled(leaf.value) && !filledKeys.has(leaf.key)) { key.nonEmpty++; filledKeys.add(leaf.key) }
    if (!seenPaths.has(leaf.path)) {
      path.count++
      seenPaths.add(leaf.path)
    }
    if (isFilled(leaf.value) && !filledPaths.has(leaf.path)) { path.nonEmpty++; filledPaths.add(leaf.path) }
  }
  const checks = summary.checks[name] || []
  if (checks.length) {
    const matchedFields = new Set()
    for (const check of checks) {
      let matched = false
      const result = event.conditions[check.token] ||= { count: 0, paths: {}, samples: [], values: {} }
      for (const value of check.expectedValues) {
        const matches = leaves.filter(leaf => (check.name.includes('.') ? leaf.path === check.name : leaf.key === check.name) &&
          String(leaf.value) === value)
        if (!matches.length) continue
        matched = true
        const valueResult = result.values[value] ||= { count: 0, paths: {}, samples: [] }
        valueResult.count++
        for (const leaf of matches) {
          const path = result.paths[leaf.path] ||= { count: 0, firstFile: filename, firstLine: line, example: leaf.value }
          path.count++
          const valuePath = valueResult.paths[leaf.path] ||= { count: 0, firstFile: filename, firstLine: line, example: leaf.value }
          valuePath.count++
        }
        if (valueResult.samples.length < 3) valueResult.samples.push({ file: filename, line, log_id: record.log_id || '',
          uid: record.user?.uid || record.uid || '', record })
      }
      if (matched) {
        result.count++
        matchedFields.add(check.name)
        if (result.samples.length < 3) result.samples.push({ file: filename, line, log_id: record.log_id || '',
          uid: record.user?.uid || record.uid || '', record })
      }
    }
    if (matchedFields.size === new Set(checks.map(check => check.name)).size) event.sameRecordMatches++
  }
}

export function compareEventSummary(summary, specs) {
  return specs.map(spec => {
    const event = summary.events[spec.name]
    const count = event?.count || 0
    const fields = spec.fields.map(name => {
      const rule = parseFieldRule(name)
      const exact = rule.name.includes('.')
      const key = event?.keys[rule.name.split('.').at(-1)]
      const paths = exact ? (key?.paths[rule.name] ? { [rule.name]: key.paths[rule.name] } : {}) : (key?.paths || {})
      const present = exact ? (key?.paths[rule.name]?.count || 0) : (key?.count || 0)
      const nonEmpty = exact ? (key?.paths[rule.name]?.nonEmpty || 0) : (key?.nonEmpty || 0)
      const match = rule.hasValue ? event?.conditions[name] : null
      const valueMatches = rule.expectedValues.map(value => ({ value,
        count: match?.values?.[value]?.count || 0,
        paths: match?.values?.[value]?.paths || {},
        samples: match?.values?.[value]?.samples || [],
      }))
      const matchedValueCount = valueMatches.filter(value => value.count > 0).length
      return { name, present, nonEmpty, paths: match?.paths || paths, matches: match?.count || 0,
        matchSamples: match?.samples || [], valueMatches, hasValue: rule.hasValue, expectedValue: rule.expectedValue,
        status: rule.hasValue ? matchedValueCount === valueMatches.length ? 'found' : matchedValueCount ? 'partial' : 'missing'
          : !present ? 'missing' : present < count ? 'partial' : 'found' }
    })
    const sameRecordMatches = event?.sameRecordMatches || 0
    const valueRules = fields.filter(field => field.hasValue)
    const valueRuleCount = new Set(valueRules.map(field => parseFieldRule(field.name).name)).size
    return { name: spec.name, count, fileCounts: event?.fileCounts || {}, status: !count ? 'missing' : fields.some(field => field.status !== 'found') ||
      (valueRuleCount > 1 && !sameRecordMatches) ? 'partial' : 'found',
      fields, samples: event?.samples || [], sameRecordMatches, valueRuleCount }
  })
}

export function buildUnmatchedRows(report, filename = '') {
  const rows = []
  const add = (event, field, issue, present = '', matches = '') => rows.push({
    event: event.name, field, issue, event_count: event.count,
    field_occurrences: present, value_hits: matches, source_file: filename,
  })
  for (const event of report) {
    if (!event.count) {
      for (const field of event.fields.length ? event.fields : [null]) {
        add(event, field?.name || '', '埋点未出现', 0, 0)
      }
      continue
    }
    for (const field of event.fields) {
      if (field.hasValue) {
        const fieldName = parseFieldRule(field.name).name
        for (const value of field.valueMatches) {
          if (!value.count) add(event, `${fieldName}=${value.value}`, '指定值未命中', field.present, 0)
        }
      } else if (field.status === 'missing') add(event, field.name, '参数未出现', 0, '')
      else if (field.status === 'partial') add(event, field.name, '参数部分缺失', field.present, '')
    }
    if (event.valueRuleCount > 1 && !event.sameRecordMatches &&
        event.fields.filter(field => field.hasValue).every(field => field.status === 'found')) {
      for (const field of event.fields.filter(field => field.hasValue)) {
        add(event, field.name, '多字段组合未命中', field.present, field.matches)
      }
    }
  }
  return rows
}

async function appendEventFile(summary, file, onProgress, sourceName = file.name) {
  if (!file.size) throw new Error(`日志文件“${file.name}”为空。`)
  const before = summary.total
  const ingest = (value, line) => addEventRecord(summary, value, line, sourceName)
  const parseLines = (text, startLine = 1) => {
    text.split(/\r?\n/).forEach((line, index) => {
      if (!line.trim()) return
      try { ingest(JSON.parse(line.replace(/^\uFEFF/, '')), startLine + index) }
      catch (error) {
        summary.invalid++
        if (summary.parseErrors.length < 5) summary.parseErrors.push(`${sourceName} 第 ${startLine + index} 行：${error.message}`)
      }
    })
  }
  if (file.size <= 25 * 1024 * 1024) {
    const text = await file.text()
    try {
      const parsed = JSON.parse(text.replace(/^\uFEFF/, ''))
      const rows = Array.isArray(parsed) ? parsed : Array.isArray(parsed.events) ? parsed.events
        : Array.isArray(parsed.data) ? parsed.data : [parsed]
      rows.forEach((record, index) => ingest(record, index + 1))
    } catch (error) {
      if (/^[\s\r\n]*\[/.test(text)) throw new Error(`JSON 数组格式无效：${error.message}`)
      parseLines(text)
    }
    onProgress(file.size)
    const count = summary.total - before
    if (!count) throw new Error(`日志文件“${file.name}”中没有找到埋点记录。请检查格式和事件字段。`)
    summary.files.push({ name: sourceName, count })
    return
  }
  const reader = file.stream().getReader()
  const decoder = new TextDecoder()
  let pending = ''
  let line = 1
  let bytes = 0
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    bytes += value.byteLength
    pending += decoder.decode(value, { stream: true })
    let split
    while ((split = pending.indexOf('\n')) >= 0) {
      parseLines(pending.slice(0, split), line)
      pending = pending.slice(split + 1)
      line++
    }
    onProgress(bytes)
  }
  pending += decoder.decode()
  if (pending.trim()) parseLines(pending, line)
  onProgress(file.size)
  const count = summary.total - before
  if (!count) throw new Error(`日志文件“${file.name}”中没有找到埋点记录。请检查格式和事件字段。`)
  summary.files.push({ name: sourceName, count })
}

export async function inspectEventFile(file, onProgress = () => {}, specs = []) {
  const summary = createEventSummary(file.name, specs)
  await appendEventFile(summary, file, onProgress)
  return summary
}

export async function inspectEventFiles(files, onProgress = () => {}, specs = []) {
  const list = [...files]
  if (!list.length) throw new Error('请先选择埋点日志文件。')
  const nameCounts = list.reduce((counts, file) => counts.set(file.name, (counts.get(file.name) || 0) + 1), new Map())
  const names = list.map((file, index) => nameCounts.get(file.name) > 1 ? `${file.name}（第 ${index + 1} 份）` : file.name)
  const summary = createEventSummary(names.join(' | '), specs)
  const totalBytes = list.reduce((sum, file) => sum + file.size, 0)
  let completedBytes = 0
  for (const [index, file] of list.entries()) {
    await appendEventFile(summary, file, bytes => onProgress(completedBytes + bytes, totalBytes, names[index]), names[index])
    completedBytes += file.size
  }
  return summary
}
