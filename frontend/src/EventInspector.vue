<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { cachedRef } from './cache'
import { download } from './local'
import { buildUnmatchedRows, compareEventSummary, importEventSpec, inspectEventFiles, parseEventSpec, parseExactEventQuery } from './eventInspector'
import { EVENT_SPEC_PROMPT } from './eventSpecPrompt'
import demoSpec from './expected_ad_events_demo.json'

const specText = cachedRef('event-inspector-spec', '')
const source = ref(null)
const sourceFiles = ref([])
const activeName = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const progress = ref(0)
const search = ref('')
const discoveredSearch = ref('')
const exactQuery = ref('')
const exactResult = ref(null)
const exactError = ref('')
const exactBusy = ref(false)
const exactProgress = ref(0)
const filter = ref('all')
const checkedSpecText = ref('')
const promptCopied = ref(false)
const promptCopyError = ref('')
const parsedSpec = computed(() => {
  try { return { rows: parseEventSpec(specText.value), error: '' } }
  catch (cause) { return { rows: [], error: cause.message } }
})
const needsRecheck = computed(() => Boolean(source.value && specText.value !== checkedSpecText.value))
const report = computed(() => source.value && !needsRecheck.value ? compareEventSummary(source.value, parsedSpec.value.rows) : [])
const unmatchedRows = computed(() => buildUnmatchedRows(report.value, source.value?.filename || ''))
const visibleReport = computed(() => {
  const terms = search.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
  return report.value.filter(item =>
    (filter.value === 'all' || item.status === filter.value) &&
    terms.every(term => [item.name, ...item.fields.map(field => field.name)]
      .some(value => value.toLowerCase().includes(term))))
})
const discovered = computed(() => Object.values(source.value?.events || {}).sort((a, b) => b.count - a.count))
const visibleDiscovered = computed(() => discovered.value.filter(item =>
  item.name.toLowerCase().includes(discoveredSearch.value.trim().toLowerCase())))
const counts = computed(() => ({
  found: report.value.filter(item => item.status === 'found').length,
  partial: report.value.filter(item => item.status === 'partial').length,
  missing: report.value.filter(item => item.status === 'missing').length,
}))
const statusLabel = { found: '完整', partial: '部分缺失', missing: '未出现' }
const fieldStatusLabel = field => !field.hasValue ? statusLabel[field.status]
  : field.valueMatches.length > 1 ? ({ found: '全部命中', partial: '部分命中', missing: '未命中' })[field.status]
    : field.matches ? '命中' : '未命中'
const formatSpecRows = rows => rows.map(item => `${item.name}${item.fields.length ? ': ' + item.fields.join(', ') : ''}`).join('\n')

async function copySpecPrompt() {
  promptCopyError.value = ''
  try {
    let copied = false
    if (navigator.clipboard?.writeText) {
      try { await navigator.clipboard.writeText(EVENT_SPEC_PROMPT); copied = true }
      catch { /* Try the browser's selection-based copy below. */ }
    }
    if (!copied) {
      const helper = document.createElement('textarea')
      helper.value = EVENT_SPEC_PROMPT
      helper.style.position = 'fixed'
      helper.style.opacity = '0'
      document.body.appendChild(helper)
      helper.select()
      copied = document.execCommand('copy')
      helper.remove()
      if (!copied) throw new Error('复制失败')
    }
    promptCopied.value = true
    setTimeout(() => { promptCopied.value = false }, 2000)
  } catch {
    promptCopyError.value = '复制失败，请检查浏览器剪贴板权限。'
  }
}

function metadataPaths(item) {
  const paths = Object.values(item.keys).flatMap(key => Object.entries(key.paths)
    .map(([path, detail]) => ({ path, ...detail })))
  const properties = paths.filter(item => item.path.startsWith('properties.'))
  return (properties.length ? properties : paths).sort((a, b) => a.path.localeCompare(b.path))
}

function addToSpec(name) {
  if (parsedSpec.value.rows.some(item => item.name === name)) return
  specText.value += `${specText.value.trim() ? '\n' : ''}${name}`
}

function loadDemoSpec() {
  specText.value = formatSpecRows(importEventSpec(JSON.stringify(demoSpec), 'demo.json'))
  notice.value = `已载入 ${demoSpec.events.length} 个埋点的示例清单。请以正式埋点文档替换后再判断缺失项。`
  error.value = ''
}

function exportSpec(format) {
  const rows = parsedSpec.value.rows
  if (parsedSpec.value.error || !rows.length) return
  if (format === 'csv') {
    const lines = [['event', 'field'], ...rows.flatMap(item => item.fields.length
      ? item.fields.map(field => [item.name, field]) : [[item.name, '']])]
    download('expected_events.csv', '\uFEFF' + lines.map(line => line.join(',')).join('\r\n'), 'text/csv;charset=utf-8')
  } else {
    download('expected_events.json', JSON.stringify({ type: 'test-tools-event-spec', version: 1,
      events: rows.map(item => ({ event: item.name, fields: item.fields })) }, null, 2))
  }
}

async function analyzeLogs(files = sourceFiles.value) {
  if (!files.length || busy.value || exactBusy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  activeName.value = ''
  progress.value = 0
  const specAtStart = specText.value
  try {
    const result = await inspectEventFiles(files,
      (bytes, total, filename) => {
        activeName.value = filename
        progress.value = Math.min(100, Math.round(bytes / total * 100))
      },
      parsedSpec.value.error ? [] : parsedSpec.value.rows)
    if (files.length !== sourceFiles.value.length || files.some((file, index) => file !== sourceFiles.value[index])) {
      exactResult.value = null
      exactError.value = ''
    }
    source.value = result
    sourceFiles.value = files
    checkedSpecText.value = specAtStart
    notice.value = `已合并 ${files.length} 份日志，共 ${result.total} 条埋点记录。`
  } catch (cause) {
    error.value = cause.message
  } finally {
    busy.value = false
    if (!error.value && needsRecheck.value && parsedSpec.value.rows.length && !parsedSpec.value.error) scheduleRecheck()
  }
}

let recheckTimer
function scheduleRecheck() {
  clearTimeout(recheckTimer)
  if (!sourceFiles.value.length || !parsedSpec.value.rows.length || parsedSpec.value.error) return
  recheckTimer = setTimeout(() => {
    if (busy.value || exactBusy.value) return
    if (needsRecheck.value) analyzeLogs()
  }, 650)
}
watch(specText, scheduleRecheck)
watch(exactQuery, () => { exactResult.value = null; exactError.value = '' })
onBeforeUnmount(() => clearTimeout(recheckTimer))

async function loadLog(event) {
  const input = event.target
  const files = [...(input.files || [])]
  input.value = ''
  if (!files.length) return
  const identity = file => `${file.name}\u0000${file.size}\u0000${file.lastModified}`
  const known = new Set(sourceFiles.value.map(identity))
  const added = files.filter(file => !known.has(identity(file)) && known.add(identity(file)))
  if (!added.length) {
    notice.value = '所选日志已导入；如需重新读取，请先移除对应文件。'
    return
  }
  await analyzeLogs([...sourceFiles.value, ...added])
}

async function removeLog(index) {
  if (busy.value || exactBusy.value) return
  const remaining = sourceFiles.value.filter((_, current) => current !== index)
  if (remaining.length) await analyzeLogs(remaining)
  else clearLogs()
}

function clearLogs() {
  if (busy.value || exactBusy.value) return
  clearTimeout(recheckTimer)
  sourceFiles.value = []
  source.value = null
  exactResult.value = null
  exactError.value = ''
  error.value = ''
  notice.value = '已清空埋点日志。'
  progress.value = 0
}

async function runExactLookup() {
  if (!sourceFiles.value.length || busy.value || exactBusy.value) return
  exactError.value = ''
  exactResult.value = null
  exactProgress.value = 0
  let specs
  try { specs = parseExactEventQuery(exactQuery.value) }
  catch (cause) { exactError.value = cause.message; return }
  exactBusy.value = true
  try {
    const summary = await inspectEventFiles(sourceFiles.value,
      (bytes, total) => { exactProgress.value = Math.min(100, Math.round(bytes / total * 100)) }, specs)
    exactResult.value = { query: exactQuery.value, event: compareEventSummary(summary, specs)[0] }
  } catch (cause) {
    exactError.value = cause.message
  } finally {
    exactBusy.value = false
    if (needsRecheck.value && parsedSpec.value.rows.length && !parsedSpec.value.error) scheduleRecheck()
  }
}

async function loadSpec(event) {
  const input = event.target
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  error.value = ''
  try {
    const parsed = importEventSpec(await file.text(), file.name)
    if (!parsed.length) throw new Error('清单中没有埋点名。')
    specText.value = formatSpecRows(parsed)
    notice.value = `已导入 ${parsed.length} 个待核对埋点。`
  } catch (cause) {
    error.value = `清单导入失败：${cause.message}`
  }
}

function csvCell(value) { return `"${String(value ?? '').replaceAll('"', '""')}"` }
function exportReport() {
  if (!source.value || parsedSpec.value.error) return
  const rows = [['埋点', '状态', '出现次数', '参数', '参数状态', '参数出现次数', '非空次数', '指定值', '指定值命中次数', '同条共同命中次数', '元数据路径', '来源文件', '首次行号', 'log_id', 'uid']]
  for (const event of report.value) {
    const fields = event.fields.length ? event.fields : [null]
    for (const field of fields) {
      for (const value of field?.hasValue ? field.valueMatches : [null]) {
        const paths = field ? Object.keys(value ? value.paths : field.paths).join(' | ') : ''
        const sample = value?.samples[0] || event.samples[0]
        rows.push([event.name, statusLabel[event.status], event.count, field?.name || '',
          value ? value.count ? '命中' : '未命中' : field ? fieldStatusLabel(field) : '',
          field?.present ?? '', field?.nonEmpty ?? '', value?.value || '', value?.count ?? '',
          event.valueRuleCount > 1 ? event.sameRecordMatches : '', paths,
          sample?.file || '', sample?.line || '', sample?.log_id || '', sample?.uid || ''])
      }
    }
  }
  download('埋点核对结果.csv', '\uFEFF' + rows.map(row => row.map(csvCell).join(',')).join('\r\n'), 'text/csv;charset=utf-8')
}

function exportUnmatched() {
  if (!unmatchedRows.value.length) return
  const columns = ['event', 'field', 'issue', 'event_count', 'field_occurrences', 'value_hits', 'source_file']
  const rows = [columns, ...unmatchedRows.value.map(item => columns.map(column => item[column]))]
  download('埋点未命中清单.csv', '\uFEFF' + rows.map(row => row.map(csvCell).join(',')).join('\r\n'), 'text/csv;charset=utf-8')
}

function displayValue(value) {
  const output = typeof value === 'string' ? value : JSON.stringify(value)
  return output?.length > 160 ? `${output.slice(0, 160)}…` : output
}
</script>

<template>
  <section class="event-inspector">
    <h2>埋点日志分析</h2>
    <p class="field-hint">可一次选多份日志，也可分轮追加；核对时合并所有已导入日志。支持逐行 JSON、JSON 数组；大文件按行读取。日志只在当前浏览器中分析。</p>
    <label>1. 导入埋点日志（可多选、可继续追加）
      <input type="file" accept=".json,.jsonl,.ndjson,application/json" multiple :disabled="busy || exactBusy" @change="loadLog">
    </label>
    <div v-if="sourceFiles.length" class="event-loaded-files">
      <div class="event-results-header"><strong>已导入 {{ sourceFiles.length }} 份日志</strong><button type="button" :disabled="busy || exactBusy" @click="clearLogs">清空全部</button></div>
      <div v-for="(file, index) in sourceFiles" :key="`${file.name}-${file.size}-${file.lastModified}`" class="event-loaded-file">
        <span>{{ source?.files[index]?.name || file.name }} · {{ source?.files[index]?.count ?? '—' }} 条</span>
        <button type="button" :disabled="busy || exactBusy" :aria-label="`移除 ${file.name}`" @click="removeLog(index)">移除</button>
      </div>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="status-success">{{ notice }}</p>
    <p v-if="busy">正在读取 {{ activeName }}：{{ progress }}%</p>
    <template v-if="source">
      <div class="event-stats">
        <div><strong>{{ source.total }}</strong><span>日志记录</span></div>
        <div><strong>{{ discovered.length }}</strong><span>实际埋点种类</span></div>
      </div>
      <p v-if="source.invalid || source.skipped" class="event-data-warning">{{ source.invalid }} 行无法解析，{{ source.skipped }} 条记录没有埋点名。
        <span v-if="source.parseErrors.length">{{ source.parseErrors.join('；') }}</span></p>
      <form class="event-exact-search" @submit.prevent="runExactLookup">
        <label>精确查找埋点和参数值
          <input v-model="exactQuery" type="search" :disabled="exactBusy" placeholder="n_ad_canshow: item_id=onlinerewards_ShopExitPop">
        </label>
        <button type="submit" :disabled="busy || exactBusy">{{ exactBusy ? `检索中 ${exactProgress}%` : '查找全部日志' }}</button>
      </form>
      <p class="field-hint">也可直接粘贴“埋点名[TAB]参数=固定值”。这里会扫描所有已导入记录；下方原始记录列表只预览前 6 条。</p>
      <p v-if="exactError" role="alert">{{ exactError }}</p>
      <div v-if="exactResult" class="event-exact-result">
        <strong>{{ exactResult.event.name }}：埋点 {{ exactResult.event.count }} 条</strong>
        <div v-for="value in exactResult.event.fields[0].valueMatches" :key="value.value">
          <code>{{ exactResult.event.fields[0].name.split('=')[0] }}={{ value.value }}</code>
          <span :class="value.count ? 'event-found' : 'event-missing'">{{ value.count ? `命中 ${value.count} 条` : '未命中' }}</span>
          <p v-for="(sample, index) in value.samples" :key="index">{{ sample.file }} 第 {{ sample.line }} 行 · UID {{ sample.uid || '—' }} · log_id {{ sample.log_id || '—' }}</p>
        </div>
      </div>
      <div class="event-results-header"><h3>所有日志里实际有的埋点</h3></div>
      <input v-model="discoveredSearch" type="search" aria-label="搜索日志埋点" placeholder="这里只搜索埋点名；固定值请在下方预期清单填写">
      <div class="event-result-list event-discovered-list">
        <details v-for="item in visibleDiscovered" :key="item.name" class="event-result">
          <summary><code>{{ item.name }}</code><span>出现 {{ item.count }} 次</span>
            <span>首次 {{ item.samples[0]?.file }} 第 {{ item.samples[0]?.line }} 行</span></summary>
          <div class="event-result-body">
            <button type="button" :disabled="parsedSpec.rows.some(spec => spec.name === item.name)" @click="addToSpec(item.name)">加入预期清单</button>
            <p class="field-hint">各文件出现次数：{{ Object.entries(item.fileCounts).map(([name, count]) => `${name} ${count} 次`).join('；') }}</p>
            <h4>元数据字段与位置</h4>
            <div class="event-field-list">
              <div v-for="field in metadataPaths(item)" :key="field.path" class="event-path">
                <code>{{ field.path }}</code><span>出现 {{ field.count }}/{{ item.count }} 次 · 首次 {{ field.firstFile }} 第 {{ field.firstLine }} 行 · 示例 {{ displayValue(field.example) }}</span>
              </div>
            </div>
            <h4>原始记录位置（最多显示前 6 条）</h4>
            <details v-for="(sample, index) in item.samples" :key="index" class="event-sample">
              <summary>{{ sample.file }} 第 {{ sample.line }} 行 · {{ sample.datetime }} · UID {{ sample.uid || '—' }} · log_id {{ sample.log_id || '—' }}</summary>
              <pre>{{ JSON.stringify(sample.record, null, 2) }}</pre>
            </details>
          </div>
        </details>
        <p v-if="!visibleDiscovered.length">没有匹配的埋点。</p>
      </div>
    </template>
    <div class="event-spec-section">
      <h3>2. 预期埋点清单（可选，用于判断哪些缺失）</h3>
      <p class="field-hint">这不是日志文件。可直接在下框输入，也可导入 TXT、CSV 或 JSON 清单；只查看日志内容时留空即可。</p>
      <label>导入预期清单文件（.txt / .csv / .json）
        <input type="file" accept=".txt,.csv,.json,text/plain,text/csv,application/json" :disabled="busy" @change="loadSpec">
      </label>
    <label>待核对埋点（多个固定值用 | 分隔，例如 item_id=SC|GC）
      <textarea v-model="specText" rows="5" spellcheck="false" placeholder="n_asset_update_AD: item_id=SC|GC"></textarea>
    </label>
    <p class="field-hint">TXT 示例：<code>n_asset_update_AD: item_id=SC|GC</code>，SC 与 GC 会分别核对，两种值都出现才算完整；也可写精确路径 <code>properties.item_id=SC|GC</code>。填写或粘贴规则后会自动重新核对已导入的日志。CSV 两列为 <code>event,field</code>；JSON 使用 <code>{"events":[{"event":"n_asset_update_AD","fields":["item_id=SC|GC"]}]}</code>。</p>
    <div class="event-spec-actions">
      <button type="button" @click="copySpecPrompt">{{ promptCopied ? '提示词已复制' : '复制清单生成提示词' }}</button>
      <button type="button" @click="loadDemoSpec">载入完整示例（14 个）</button>
      <button type="button" @click="download('expected_ad_events_demo.json', JSON.stringify(demoSpec, null, 2))">下载示例 JSON</button>
      <button type="button" :disabled="!!parsedSpec.error || !parsedSpec.rows.length" @click="exportSpec('json')">导出当前清单 JSON</button>
      <button type="button" :disabled="!!parsedSpec.error || !parsedSpec.rows.length" @click="exportSpec('csv')">导出当前清单 CSV</button>
      <button type="button" :disabled="!specText" @click="specText = ''">清空预期清单</button>
    </div>
    <p v-if="promptCopyError" role="alert">{{ promptCopyError }}</p>
    <p class="field-hint">示例覆盖这份日志中出现的 14 种埋点及其共同出现的 230 个字段，仅用于演示；正式缺失检查请导入独立的产品埋点清单。</p>
    <p v-if="parsedSpec.error" role="alert">{{ parsedSpec.error }}</p>
    <div class="event-spec-actions" v-if="sourceFiles.length && parsedSpec.rows.length && !parsedSpec.error">
      <button type="button" class="primary" :disabled="busy" @click="analyzeLogs()">{{ busy ? '核对中…' : '按当前清单核对' }}</button>
      <span v-if="needsRecheck" class="event-data-warning">清单已修改，正在准备重新核对所有已导入日志。</span>
    </div>
    </div>
    <template v-if="source && !parsedSpec.error && parsedSpec.rows.length && !needsRecheck">
      <div class="event-stats event-check-stats">
        <div><strong>{{ counts.found }}</strong><span>完整</span></div>
        <div><strong>{{ counts.partial }}</strong><span>部分缺失</span></div>
        <div><strong>{{ counts.missing }}</strong><span>未出现</span></div>
      </div>
      <div class="event-results-header">
        <h3>清单核对结果</h3>
        <div class="event-spec-actions">
          <button type="button" :disabled="!unmatchedRows.length" @click="exportUnmatched">导出未命中（{{ unmatchedRows.length }}）</button>
          <button type="button" :disabled="!report.length" @click="exportReport">导出完整结果</button>
        </div>
      </div>
      <div class="event-filters">
        <input v-model="search" type="search" aria-label="搜索埋点或参数" placeholder="搜索埋点名、参数或固定值">
        <select v-model="filter" aria-label="筛选状态">
          <option value="all">全部</option><option value="found">完整</option>
          <option value="partial">部分缺失</option><option value="missing">未出现</option>
        </select>
      </div>
      <p v-if="!visibleReport.length">当前筛选没有结果。</p>
      <div v-else class="event-result-list">
        <details v-for="event in visibleReport" :key="event.name" class="event-result">
          <summary><code>{{ event.name }}</code><span :class="`event-${event.status}`">{{ statusLabel[event.status] }}</span>
            <span>出现 {{ event.count }} 次</span><span v-if="event.fields.length">参数 {{ event.fields.filter(field => field.status === 'found').length }}/{{ event.fields.length }} 完整</span></summary>
          <div class="event-result-body">
            <p v-if="!event.count">已导入的日志中没有该埋点。请确认日志的账号、渠道、时间范围和触发步骤。</p>
            <template v-else>
              <p class="field-hint">各文件出现次数：{{ Object.entries(event.fileCounts).map(([name, count]) => `${name} ${count} 次`).join('；') }}</p>
              <div v-if="event.fields.length" class="event-field-list">
                <div v-for="field in event.fields" :key="field.name">
                  <code>{{ field.name }}</code><span :class="`event-${field.status}`">{{ fieldStatusLabel(field) }}</span>
                  <span v-if="field.hasValue">固定值命中 {{ field.valueMatches.filter(value => value.count).length }}/{{ field.valueMatches.length }} 种；字段出现 {{ field.present }}/{{ event.count }} 次</span>
                  <span v-else>出现 {{ field.present }}/{{ event.count }} 次；非空 {{ field.nonEmpty }} 次</span>
                  <template v-if="!field.hasValue"><div v-for="(detail, path) in field.paths" :key="path" class="event-path"><code>{{ path }}</code>
                    <span>{{ detail.firstFile }} 第 {{ detail.firstLine }} 行 · 示例 {{ displayValue(detail.example) }}</span></div></template>
                  <small v-if="!field.present">未在该埋点的元数据中找到此参数。</small>
                  <div v-for="value in field.valueMatches" :key="value.value" class="event-value-result">
                    <code>{{ value.value }}</code><span :class="value.count ? 'event-found' : 'event-missing'">{{ value.count ? `命中 ${value.count} 次` : '未命中' }}</span>
                    <small v-if="Object.keys(value.paths).length">路径：{{ Object.keys(value.paths).join('、') }}</small>
                    <small v-for="(sample, index) in value.samples" :key="index">{{ sample.file }} 第 {{ sample.line }} 行 · log_id {{ sample.log_id || '—' }} · UID {{ sample.uid || '—' }}</small>
                  </div>
                </div>
              </div>
              <p v-if="event.valueRuleCount > 1">所有固定值条件同时命中同一条记录：{{ event.sameRecordMatches }} 次。</p>
              <h4>原始记录位置（最多显示前 6 条）</h4>
              <details v-for="(sample, index) in event.samples" :key="index" class="event-sample">
                <summary>{{ sample.file }} 第 {{ sample.line }} 行 · {{ sample.datetime }} · UID {{ sample.uid || '—' }} · log_id {{ sample.log_id || '—' }}</summary>
                <pre>{{ JSON.stringify(sample.record, null, 2) }}</pre>
              </details>
            </template>
          </div>
        </details>
      </div>
    </template>
  </section>
</template>

<style scoped>
.event-inspector { min-width: 0; }
.event-spec-actions { display: flex; flex-wrap: wrap; gap: 8px; margin: -3px 0 14px; }
.event-loaded-files { margin: 12px 0; padding: 10px 12px; border: 1px solid var(--line); border-radius: 9px; }
.event-loaded-file { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 5px 0; }
.event-loaded-file + .event-loaded-file { border-top: 1px solid var(--line); }
.event-loaded-file span { overflow-wrap: anywhere; }
.event-exact-search { display: flex; align-items: end; gap: 8px; margin: 12px 0 6px; }
.event-exact-search label { flex: 1; min-width: 0; margin: 0; }
.event-exact-search button { flex: 0 0 auto; }
.event-exact-result { display: grid; gap: 8px; margin: 12px 0 18px; padding: 12px; border: 1px solid var(--line); border-radius: 9px; background: #f5faf7; }
.event-exact-result > div { display: flex; flex-wrap: wrap; gap: 5px 12px; }
.event-exact-result p { flex: 1 0 100%; margin: 0; font-size: 12px; overflow-wrap: anywhere; }
.event-stats { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 20px 0; }
.event-check-stats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.event-spec-section { margin-top: 24px; padding-top: 20px; border-top: 1px solid var(--line); }
.event-spec-section h3 { margin: 0 0 10px; }
.event-discovered-list { margin: 12px 0; }
.event-discovered-list .event-field-list > .event-path { margin: 0; }
.event-stats > div { display: grid; padding: 12px; border: 1px solid var(--line); border-radius: 9px; background: #f5faf7; }
.event-stats strong { font-size: 21px; }
.event-stats span, .event-result summary > span:last-child, .event-path span { color: var(--muted); font-size: 12px; }
.event-data-warning { color: #975918; }
.event-results-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.event-results-header h3 { margin: 0; }
.event-filters { display: flex; gap: 8px; margin: 12px 0; }
.event-filters input { flex: 1; }
.event-filters select { flex: 0 0 155px; }
.event-result-list { max-height: min(58vh, 650px); overflow: auto; border: 1px solid var(--line); border-radius: 9px; }
.event-result + .event-result { border-top: 1px solid var(--line); }
.event-result > summary { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; padding: 11px 13px; cursor: pointer; }
.event-result > summary code { min-width: 190px; font-weight: 600; }
.event-found { color: #176349; font-weight: 700; }
.event-partial { color: #9a5a16; font-weight: 700; }
.event-missing { color: #ad2935; font-weight: 700; }
.event-result-body { padding: 0 13px 14px; }
.event-field-list { display: grid; gap: 8px; }
.event-field-list > div { padding: 9px 10px; border-radius: 8px; background: #f5faf7; }
.event-field-list > div > span { margin-left: 12px; }
.event-path { display: flex; flex-wrap: wrap; gap: 8px; margin: 5px 0 0 14px; }
.event-field-list small { display: block; margin-top: 5px; color: var(--muted); }
.event-value-result { display: flex; flex-wrap: wrap; align-items: baseline; gap: 3px 12px; margin: 6px 0 0 14px; padding: 7px 9px; border-left: 3px solid var(--line); background: #fff; }
.event-value-result small { flex: 1 0 100%; margin: 0; }
.event-result-body h4 { margin: 16px 0 7px; }
.event-sample { border-top: 1px solid var(--line); padding: 6px 0; }
.event-sample summary { cursor: pointer; overflow-wrap: anywhere; font-size: 12px; }
.event-sample pre { max-height: 300px; margin: 8px 0; font-size: 11px; }
@media (max-width: 720px) { .event-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); } .event-result > summary code { min-width: 0; } .event-exact-search { flex-wrap: wrap; } }
</style>
