<script setup>
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, ref, shallowRef } from 'vue'
import { cachedRef } from './cache'
import { download, request, streamRequest, copyText } from './local'

const devices = ref([])
const device = cachedRef('android:log-device', '')
const packageName = cachedRef('android:log-package', '')
const packages = ref([])
const packageChoice = ref('')
const keyword = ref('')
const lines = shallowRef([])
const running = ref(false)
const error = ref('')
const message = ref('')
const follow = ref(true)
const output = ref(null)
let controller = null
let flushTimer = null
let pending = []

const visibleLines = computed(() => {
  const words = keyword.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
  return words.length ? lines.value.filter(line => words.every(word => line.toLowerCase().includes(word))) : lines.value
})
const visibleText = computed(() => visibleLines.value.join('\n'))

function flushLines() {
  if (!pending.length) return
  lines.value = [...lines.value, ...pending].slice(-5000)
  pending = []
  if (follow.value) nextTick(() => { if (output.value) output.value.scrollTop = output.value.scrollHeight })
}

async function refreshDevices() {
  try {
    devices.value = (await request('android/devices')).devices
    if (!devices.value.some(item => item.id === device.value)) device.value = devices.value[0]?.id ?? ''
    await refreshPackages()
  } catch (cause) { error.value = cause.message }
}

async function refreshPackages() {
  if (!device.value) return
  try {
    packages.value = (await request('android/packages', { device: device.value })).packages
    packageChoice.value = packages.value.includes(packageName.value) ? packageName.value : '__manual__'
    error.value = ''
  } catch (cause) {
    error.value = cause.message.includes('未知接口')
      ? '当前运行的本地服务仍是旧版。请关闭旧服务，重新运行 start.bat，再刷新页面。'
      : cause.message
  }
}

function stop() {
  controller?.abort()
  controller = null
  if (flushTimer) clearInterval(flushTimer)
  flushTimer = null
  flushLines()
  running.value = false
  message.value = '已停止抓取'
}

function clearLines() { lines.value = [] }

function selectPackage() {
  if (packageChoice.value !== '__manual__') packageName.value = packageChoice.value
}

async function start() {
  if (running.value) return
  if (!device.value || !packageName.value.trim()) { error.value = '请选择设备并填写应用包名'; return }
  error.value = ''
  message.value = '正在连接日志…'
  lines.value = []
  pending = []
  controller = new AbortController()
  flushTimer = setInterval(flushLines, 150)
  running.value = true
  try {
    await streamRequest('android/log-stream', { device: device.value, package: packageName.value.trim() }, event => {
      if (event.type === 'started') message.value = `正在抓取 ${event.package}（PID ${event.pid}）`
      if (event.type === 'line') pending.push(event.line)
      if (event.type === 'error') error.value = event.message
    }, controller.signal)
  } catch (cause) {
    if (cause.name !== 'AbortError') error.value = cause.message
  } finally {
    if (flushTimer) clearInterval(flushTimer)
    flushTimer = null
    flushLines()
    running.value = false
    controller = null
  }
}

async function copy() {
  try { await copyText(visibleLines.value.join('\n')); message.value = '已复制当前筛选结果' }
  catch { error.value = '复制失败，请检查剪贴板权限' }
}

onActivated(refreshDevices)
onDeactivated(stop)
onBeforeUnmount(stop)
</script>

<template>
  <section class="panel android-logs">
    <div class="panel-header"><h2>Android 日志</h2><span class="field-hint">按应用进程抓取 logcat</span></div>
    <div class="log-controls">
      <label>设备<select v-model="device" @change="refreshPackages"><option value="">请选择设备</option><option v-for="item in devices" :key="item.id" :value="item.id">{{ item.name }}</option></select></label>
      <button type="button" @click="refreshDevices">刷新设备</button>
      <label>选择应用<select v-model="packageChoice" @change="selectPackage"><option value="">请选择应用</option><option v-for="item in packages" :key="item" :value="item">{{ item }}</option><option value="__manual__">手动输入包名…</option></select></label>
      <button type="button" :disabled="!device" @click="refreshPackages">刷新应用列表</button>
      <label v-if="packageChoice === '__manual__'">应用包名<input v-model.trim="packageName" placeholder="com.example.app"></label><span v-else></span>
      <label>筛选关键词<input v-model="keyword" placeholder="输入关键词；多个词用空格分隔"></label>
    </div>
    <div class="log-actions">
      <button v-if="!running" type="button" class="primary" @click="start">开始抓取</button>
      <button v-else type="button" @click="stop">停止抓取</button>
      <button type="button" :disabled="!visibleLines.length" @click="copy">复制筛选结果</button>
      <button type="button" :disabled="!visibleLines.length" @click="download('android-logcat.txt', visibleText, 'text/plain;charset=utf-8')">下载筛选结果</button>
      <button type="button" :disabled="!lines.length" @click="clearLines">清空</button>
      <label class="log-follow"><input v-model="follow" type="checkbox">自动滚动</label>
    </div>
    <p class="field-hint">先在手机上打开应用。只显示该应用主进程的日志；关键词只影响显示，切换筛选不会重新抓取。最多保留最近 5000 行。</p>
    <p v-if="message" class="field-hint">{{ message }} · 显示 {{ visibleLines.length }} / {{ lines.length }} 行</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <textarea ref="output" class="android-log-output" :value="visibleText" readonly spellcheck="false" aria-label="Android 实时日志"></textarea>
  </section>
</template>

<style scoped>
.log-controls { display: grid; grid-template-columns: minmax(0,1fr) auto; gap: 12px; align-items: end; }
.log-controls label:last-child { grid-column: 1 / -1; }
.log-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin: 14px 0; }
.log-follow { display: inline-flex; gap: 6px; align-items: center; }
.log-follow input { width: auto; }
.android-log-output { width: 100%; height: min(58vh, 540px); min-height: 320px; overflow: auto; white-space: pre; background: #132822; color: #d6f6e7; padding: 14px; border-radius: 8px; font: 12px/1.5 Consolas, monospace; resize: vertical; }
@media (max-width: 680px) { .log-controls { grid-template-columns: 1fr; } .log-controls label:last-child { grid-column: auto; } }
</style>
