import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { addEventRecord, buildUnmatchedRows, compareEventSummary, createEventSummary, importEventSpec, parseExactEventQuery,
  inspectEventFile, inspectEventFiles, parseEventSpec } from '../src/eventInspector.js'

test('finds event fields, metadata paths, and source locations', () => {
  const summary = createEventSummary('events.json')
  addEventRecord(summary, { type: 'n_asset_update_AD', log_id: 'a1', user: { uid: '42' },
    properties: { item_id: 'SC', value: 100, source: '1', ecpm_type: '2' } }, 171)
  addEventRecord(summary, { type: 'n_asset_update_AD', log_id: 'a2',
    properties: { item_id: 'GC', value: 50, source: '2' } }, 172)
  const specs = parseEventSpec('n_asset_update_AD: item_id, value, source, ecpm_type\nn_missing: id')
  const [found, missing] = compareEventSummary(summary, specs)
  assert.equal(found.count, 2)
  assert.equal(found.status, 'partial')
  assert.equal(found.fields[0].paths['properties.item_id'].firstLine, 171)
  assert.equal(found.fields[3].present, 1)
  assert.equal(found.samples[0].log_id, 'a1')
  assert.equal(found.samples[0].uid, '42')
  assert.equal(missing.status, 'missing')
})

test('imports a JSON event list and parses JSON Lines with a broken line', async () => {
  const specs = importEventSpec('[{"event":"event_a","fields":["id"]},{"event":"event_b"}]', 'spec.json')
  assert.equal(specs.length, 2)
  const content = '{"type":"event_a","properties":{"id":1}}\nnot-json\n{"type":"event_b"}\n'
  const file = { name: 'events.json', size: content.length, text: async () => content }
  const summary = await inspectEventFile(file)
  assert.equal(summary.total, 2)
  assert.equal(summary.invalid, 1)
  assert.equal(summary.events.event_b.samples[0].line, 3)
  assert.equal(compareEventSummary(summary, specs)[0].status, 'found')
})

test('accepts a JSON array', async () => {
  const content = '[{"type":"one"},{"type":"two"}]'
  const summary = await inspectEventFile({ name: 'array.json', size: content.length, text: async () => content })
  assert.equal(summary.total, 2)
  assert.deepEqual(Object.keys(summary.events), ['one', 'two'])
})

test('combines multiple log rounds and keeps each match tied to its source file', async () => {
  const file = (name, content) => ({ name, size: content.length, text: async () => content })
  const first = file('round-1.jsonl', '{"type":"asset","properties":{"item_id":"SC"}}\n')
  const second = file('round-2.jsonl', '{"type":"asset","properties":{"item_id":"GC"}}\n{"type":"other"}\n')
  const specs = parseEventSpec('asset: item_id=SC|GC\nother: id')
  const progress = []
  const summary = await inspectEventFiles([first, second], (bytes, total, name) => progress.push([bytes, total, name]), specs)
  assert.equal(summary.total, 3)
  assert.deepEqual(summary.files, [{ name: 'round-1.jsonl', count: 1 }, { name: 'round-2.jsonl', count: 2 }])
  assert.deepEqual(summary.events.asset.fileCounts, { 'round-1.jsonl': 1, 'round-2.jsonl': 1 })
  assert.equal(summary.events.asset.keys.item_id.paths['properties.item_id'].firstFile, 'round-1.jsonl')
  const [asset] = compareEventSummary(summary, specs)
  assert.equal(asset.status, 'found')
  assert.deepEqual(asset.fields[0].valueMatches.map(value => [value.count, value.samples[0].file, value.samples[0].line]),
    [[1, 'round-1.jsonl', 1], [1, 'round-2.jsonl', 1]])
  assert.deepEqual(buildUnmatchedRows(compareEventSummary(summary, specs)), [{
    event: 'other', field: 'id', issue: '参数未出现', event_count: 1,
    field_occurrences: 0, value_hits: '', source_file: '',
  }])
  assert.deepEqual(progress.at(-1), [first.size + second.size, first.size + second.size, 'round-2.jsonl'])
  const firstOnly = await inspectEventFiles([first], () => {}, specs)
  assert.equal(compareEventSummary(firstOnly, specs)[0].status, 'partial')
  const duplicateNames = await inspectEventFiles([first, file('round-1.jsonl', '{"type":"asset","properties":{"item_id":"GC"}}\n')], () => {}, specs)
  assert.equal(duplicateNames.files.length, 2)
  assert.notEqual(duplicateNames.files[0].name, duplicateNames.files[1].name)
  assert.equal(compareEventSummary(duplicateNames, specs)[0].status, 'found')
})

test('streams large JSON Lines across chunk boundaries', async () => {
  const encoder = new TextEncoder()
  const chunks = [encoder.encode('{"type":"one"}\n{"type":"t'), encoder.encode('wo","properties":{"id":2}}\n')]
  const file = { name: 'large.jsonl', size: 26 * 1024 * 1024,
    stream: () => new ReadableStream({ start(controller) { chunks.forEach(chunk => controller.enqueue(chunk)); controller.close() } }) }
  const summary = await inspectEventFile(file)
  assert.equal(summary.total, 2)
  assert.equal(summary.invalid, 0)
  assert.equal(summary.events.two.samples[0].line, 2)
})

test('the complete demo imports and survives JSON and CSV round trips', () => {
  const demo = JSON.parse(readFileSync(new URL('../src/expected_ad_events_demo.json', import.meta.url), 'utf8'))
  const expected = importEventSpec(JSON.stringify(demo), 'expected_ad_events_demo.json')
  assert.equal(expected.length, 14)
  assert.equal(expected.reduce((count, item) => count + item.fields.length, 0), 230)
  assert.deepEqual(expected.find(item => item.name === 'n_asset_update_AD').fields.filter(field =>
    ['properties.item_id', 'properties.value', 'properties.source', 'properties.ecpm_type'].includes(field)).sort(),
  ['properties.ecpm_type', 'properties.item_id', 'properties.source', 'properties.value'])
  const json = JSON.stringify({ type: 'test-tools-event-spec', version: 1, events: expected.map(item => ({ event: item.name, fields: item.fields })) })
  assert.deepEqual(importEventSpec(json, 'expected_events.json'), expected)
  const csv = ['event,field', ...expected.flatMap(item => item.fields.map(field => `${item.name},${field}`))].join('\n')
  assert.deepEqual(importEventSpec(csv, 'expected_events.csv'), expected)
})

test('checks a fixed item_id value and returns its matching source row', () => {
  const specs = parseEventSpec('n_asset_update_AD: item_id=SC, source=1')
  assert.deepEqual(importEventSpec('event,field\nn_asset_update_AD,item_id=SC\nn_asset_update_AD,source=1', 'rules.csv'), specs)
  const summary = createEventSummary('events.json', specs)
  addEventRecord(summary, { type: 'n_asset_update_AD', log_id: 'first', properties: { item_id: 'GC', source: '1' } }, 8)
  addEventRecord(summary, { type: 'n_asset_update_AD', log_id: 'match', properties: { item_id: 'SC', source: '1' } }, 9)
  const [result] = compareEventSummary(summary, specs)
  assert.equal(result.fields[0].matches, 1)
  assert.equal(result.fields[0].matchSamples[0].line, 9)
  assert.equal(result.sameRecordMatches, 1)
  assert.equal(result.status, 'found')
  const absent = compareEventSummary(summary, parseEventSpec('n_asset_update_AD: item_id=BONUS'))[0]
  assert.equal(absent.fields[0].matches, 0)
  assert.equal(absent.status, 'partial')
})

test('finds a fixed value after the first six displayed samples with a tab-separated rule', async () => {
  const specs = parseEventSpec('n_ad_canshow\titem_id=onlinerewards_ShopExitPop')
  const content = [...Array.from({ length: 8 }, () => JSON.stringify({ type: 'n_ad_canshow',
    properties: { item_id: 'other' } })), JSON.stringify({ type: 'n_ad_canshow',
    log_id: 'late-hit', properties: { item_id: 'onlinerewards_ShopExitPop' } })].join('\n')
  const summary = await inspectEventFile({ name: 'round.jsonl', size: content.length, text: async () => content }, () => {}, specs)
  const [result] = compareEventSummary(summary, specs)
  assert.equal(result.count, 9)
  assert.equal(result.samples.length, 6)
  assert.equal(result.status, 'found')
  assert.equal(result.fields[0].valueMatches[0].count, 1)
  assert.equal(result.fields[0].valueMatches[0].samples[0].line, 9)
  assert.equal(result.fields[0].valueMatches[0].samples[0].log_id, 'late-hit')
})

test('accepts pasted event and fixed-value queries for direct lookup', () => {
  const expected = parseEventSpec('n_ad_canshow: item_id=onlinerewards_ShopExitPop')
  assert.deepEqual(parseExactEventQuery('n_ad_canshow\titem_id=onlinerewards_ShopExitPop'), expected)
  assert.deepEqual(parseExactEventQuery('n_ad_canshow item_id=onlinerewards_ShopExitPop'), expected)
  assert.deepEqual(parseExactEventQuery('n_ad_canshow: item_id=onlinerewards_ShopExitPop'), expected)
  assert.throws(() => parseExactEventQuery('n_ad_canshow'), /参数=固定值/)
})

test('checks each value in one item_id rule without requiring both in one record', () => {
  const specs = parseEventSpec('n_asset_update_AD: item_id=SC|GC')
  const summary = createEventSummary('events.json', specs)
  addEventRecord(summary, { type: 'n_asset_update_AD', log_id: 'sc', properties: { item_id: 'SC' } }, 3)
  addEventRecord(summary, { type: 'n_asset_update_AD', log_id: 'gc', properties: { item_id: 'GC' } }, 7)
  const [result] = compareEventSummary(summary, specs)
  assert.equal(result.status, 'found')
  assert.equal(result.fields[0].matches, 2)
  assert.deepEqual(result.fields[0].valueMatches.map(value => [value.value, value.count, value.samples[0].line]),
    [['SC', 1, 3], ['GC', 1, 7]])
  assert.equal(result.valueRuleCount, 1)
  const partialSpecs = parseEventSpec('n_asset_update_AD: item_id=SC|GC|BONUS')
  const partialSummary = createEventSummary('events.json', partialSpecs)
  addEventRecord(partialSummary, { type: 'n_asset_update_AD', properties: { item_id: 'SC' } }, 3)
  addEventRecord(partialSummary, { type: 'n_asset_update_AD', properties: { item_id: 'GC' } }, 7)
  const [partial] = compareEventSummary(partialSummary, partialSpecs)
  assert.equal(partial.fields[0].status, 'partial')
  assert.equal(partial.status, 'partial')
})

test('separate lines for values of the same field do not require a joint record', () => {
  const specs = parseEventSpec('n_asset_update_AD: item_id=SC\nn_asset_update_AD: item_id=GC')
  const summary = createEventSummary('events.json', specs)
  addEventRecord(summary, { type: 'n_asset_update_AD', properties: { item_id: 'SC' } }, 1)
  addEventRecord(summary, { type: 'n_asset_update_AD', properties: { item_id: 'GC' } }, 2)
  const [result] = compareEventSummary(summary, specs)
  assert.equal(result.status, 'found')
  assert.equal(result.valueRuleCount, 1)
})

test('exports only unmatched events, fields, values, and combinations for rechecking', () => {
  const specs = parseEventSpec('never_seen: id\npartial_field: code\nasset: item_id=SC|GC\ncombo: item_id=SC, source=1')
  const summary = createEventSummary('events.jsonl', specs)
  addEventRecord(summary, { type: 'partial_field', properties: { code: 'x' } }, 1)
  addEventRecord(summary, { type: 'partial_field', properties: {} }, 2)
  addEventRecord(summary, { type: 'asset', properties: { item_id: 'SC' } }, 3)
  addEventRecord(summary, { type: 'combo', properties: { item_id: 'SC' } }, 4)
  addEventRecord(summary, { type: 'combo', properties: { source: '1' } }, 5)
  const unmatched = buildUnmatchedRows(compareEventSummary(summary, specs), summary.filename)
  assert.deepEqual(unmatched.map(row => [row.event, row.field, row.issue]), [
    ['never_seen', 'id', '埋点未出现'],
    ['partial_field', 'code', '参数部分缺失'],
    ['asset', 'item_id=GC', '指定值未命中'],
    ['combo', 'item_id=SC', '多字段组合未命中'],
    ['combo', 'source=1', '多字段组合未命中'],
  ])
  const csv = ['event,field,issue,event_count', ...unmatched.map(row =>
    `${row.event},${row.field},${row.issue},${row.event_count}`)].join('\n')
  assert.deepEqual(importEventSpec(csv, 'unmatched.csv').map(item => item.name),
    ['never_seen', 'partial_field', 'asset', 'combo'])
})
