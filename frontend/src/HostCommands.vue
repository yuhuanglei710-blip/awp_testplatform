<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { cachedRef } from './cache'
import { request, newLocalId, copyText } from './local'

const props = defineProps({ host: { type: Object, required: true }, section: { type: String, required: true } })
const sets = cachedRef('ssh-command-sets', [])
const selectedSet = ref('')
const search = ref('')
const editor = ref(null)
const editorMode = ref('')
const draftName = ref('')
const draftCommand = ref('')
const importText = ref('')
const dialogError = ref('')
const matchingSets = computed(() => {
  const query = search.value.trim().toLowerCase()
  return sets.value.filter(item => item.name.toLowerCase().includes(query) || item.command.toLowerCase().includes(query))
})
const filteredSets = computed(() => sets.value.filter(item =>
  item.id === selectedSet.value || matchingSets.value.includes(item)))
const command = ref('')
const parameterValues = ref({})
const placeholder = /\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}/g
const parameterNames = computed(() =>
  [...new Set(Array.from(command.value.matchAll(placeholder), match => match[1]))])
const parameterToken = /^[A-Za-z0-9_./:@+-]+$/

function sendCommand() {
  error.value = ''
  for (const parameter of parameterNames.value) {
    const value = String(parameterValues.value[parameter] ?? '')
    if (!parameterToken.test(value)) {
      error.value = `参数 ${parameter} 只能填写英文、数字或 _ . / : @ + -，且不能为空。`
      return
    }
  }
  const rendered = command.value.replace(placeholder, (_, parameter) => parameterValues.value[parameter])
  void send(rendered.replace(/\r\n/g, '\n').trimEnd() + '\n', !selectedSet.value)
}
const mode = ref('')
const target = ref('')
const output = ref('')
const screen = ref(null)
const status = ref('')
const error = ref('')
const delay = ref(2)
const mailTypes = [
  { id: 'daily', name: '每日定时邮件', fields: ['run_at_day_hour', 'run_at_day_min', 'run_at_day_sec'] },
  { id: 'official', name: '官网 VIP 邮件', fields: ['official_mail_run_at_hour', 'official_mail_run_at_min', 'official_mail_run_at_sec'] },
]
const customMailTypes = cachedRef('ssh-mail-time-types', [])
const selectedMailType = cachedRef('ssh-mail-time-type', 'daily')
const officialTest = ref(true)
const activeMailType = computed(() =>
  [...mailTypes, ...customMailTypes.value].find(item => item.id === selectedMailType.value) || mailTypes[0])
const draftMailName = ref('')
const draftMailFields = ref(['', '', ''])
const mailTypeError = ref('')

function addMailType() {
  const fields = draftMailFields.value.map(field => field.trim())
  if (!draftMailName.value.trim() || new Set(fields).size !== 3 ||
      fields.some(field => !/^[A-Za-z_][A-Za-z0-9_]{0,127}$/.test(field) || field === 'official_mail_test_server')) {
    mailTypeError.value = '请填写类型名称和三个不同的配置字段名。'
    return
  }
  const id = newLocalId()
  customMailTypes.value = [...customMailTypes.value, { id, name: draftMailName.value.trim(), fields }]
  selectedMailType.value = id
  draftMailName.value = ''
  draftMailFields.value = ['', '', '']
  mailTypeError.value = ''
}
const working = ref(false)
const sending = ref(false)
const ready = computed(() => Boolean(props.host.id && props.host.host && props.host.user))
const canSend = computed(() => Boolean(mode.value && mode.value !== 'mail' && !working.value && !sending.value && token))
let token = ''
let timer
let generation = 0

function close() {
  generation++
  clearTimeout(timer)
  const closing = token
  token = ''
  const closingMode = mode.value
  mode.value = ''
  working.value = false
  sending.value = false
  if (closing && closingMode !== 'mail') {
    void request('host/session/close', { token: closing }).catch(() => {})
  }
}

onBeforeUnmount(close)

async function poll(active) {
  if (active !== generation) return
  try {
    const result = await request('host/session/poll', { token })
    if (active !== generation) return
    output.value = (output.value + result.output).slice(-100000)
    await nextTick()
    if (active !== generation) return
    if (screen.value && result.output) screen.value.scrollTop = screen.value.scrollHeight
    if (result.done) {
      status.value = result.status === null || result.status === -1
        ? '会话已结束，未收到远端退出状态'
        : (mode.value === 'mail' && result.status === 0 ? '邮件任务重启命令执行完成' : `会话已结束（退出码 ${result.status}）`)
      close()
    } else {
      timer = setTimeout(() => poll(active), result.output ? 100 : 500)
    }
  } catch (failure) {
    if (active !== generation) return
    error.value = failure.message
    close()
  }
}

async function open(kind) {
  if (!ready.value || mode.value) return
  const active = ++generation
  mode.value = kind
  working.value = true
  target.value = `${props.host.user}@${props.host.host}:${props.host.port}`
  status.value = ''
  error.value = ''
  output.value = ''
  try {
    const result = await request('host/session/open', {
      ...props.host, mode: kind, minutes: Number(delay.value),
      fields: activeMailType.value.fields, officialTest: activeMailType.value.id === 'official' && officialTest.value,
    })
    if (active !== generation) {
      if (kind !== 'mail') void request('host/session/close', result).catch(() => {})
      return
    }
    token = result.token
    working.value = false
    void poll(active)
  } catch (failure) {
    if (active !== generation) return
    error.value = failure.message
    close()
  }
}

watch(() => [props.host.id, props.host.host, props.host.user, props.host.port], () => {
  if (mode.value && mode.value !== 'mail') {
    close()
    status.value = '主机已切换，会话已断开'
  }
})

async function send(value, clear = false) {
  if (!canSend.value) return
  const active = generation
  sending.value = true
  error.value = ''
  try {
    await request('host/session/input', { token, input: value })
    if (active === generation && clear) command.value = ''
  } catch (failure) {
    if (active === generation) error.value = failure.message
  } finally {
    if (active === generation) sending.value = false
  }
}

function loadSet() {
  parameterValues.value = {}
  command.value = sets.value.find(item => item.id === selectedSet.value)?.command || ''
}

function openEditor(kind) {
  const current = sets.value.find(item => item.id === selectedSet.value)
  editorMode.value = kind
  draftName.value = kind === 'edit' ? current.name : ''
  draftCommand.value = kind === 'edit' ? command.value : (selectedSet.value ? '' : command.value)
  importText.value = ''
  dialogError.value = ''
  editor.value.showModal()
}

function saveSet() {
  let name = draftName.value
  let text = draftCommand.value
  if (editorMode.value === 'import') {
    try {
      const shared = JSON.parse(importText.value)
      if (shared?.type !== 'test-tools-ssh-command-set' || shared.version !== 1) throw new Error()
      name = shared.name
      text = shared.command
    } catch {
      dialogError.value = '请粘贴通过“分享指令集”复制的完整内容。'
      return
    }
  }
  if (typeof name !== 'string' || !name.trim() || name.trim().length > 80 ||
      typeof text !== 'string' || !text.trim()) {
    dialogError.value = '请填写命令以及 1 至 80 字的指令集名称。'
    return
  }
  const editing = editorMode.value === 'edit'
  const id = editing ? selectedSet.value : newLocalId()
  const item = { id, name: name.trim(), command: text }
  sets.value = editing ? sets.value.map(saved => saved.id === id ? item : saved) : [...sets.value, item]
  search.value = ''
  selectedSet.value = id
  loadSet()
  editor.value.close()
  status.value = `已保存“${item.name}”`
}

async function shareSet() {
  const item = sets.value.find(item => item.id === selectedSet.value)
  if (!item) return
  error.value = ''
  try {
    await copyText(JSON.stringify({
      type: 'test-tools-ssh-command-set', version: 1, name: item.name, command: item.command,
    }, null, 2))
    status.value = '已复制分享内容，对方可通过“导入指令集”粘贴使用。'
  } catch {
    error.value = '无法访问剪贴板，请检查浏览器的剪贴板权限。'
  }
}

function deleteSet() {
  sets.value = sets.value.filter(item => item.id !== selectedSet.value)
  selectedSet.value = ''
  loadSet()
  status.value = '已删除指令集'
}
</script>

<template>
  <div class="host-commands">

    <div v-show="section === 'commands'" class="command-actions">
      <button type="button" :disabled="!ready || !!mode" @click="open('shell')">打开 SSH Shell</button>
      <button type="button" :disabled="!ready || !!mode" @click="open('redis')">进入 Redis（./redis-awp）</button>
      <button v-if="mode && mode !== 'mail'" type="button" @click="close">断开</button>
      <button v-if="mode && mode !== 'mail'" type="button" :disabled="!canSend" @click="send(String.fromCharCode(3))">发送 Ctrl+C</button>
    </div>
    <div v-show="section === 'mail'" class="command-panel">
      <label>邮件发送时间类型
        <select v-model="selectedMailType" :disabled="!!mode">
          <option v-for="item in [...mailTypes, ...customMailTypes]" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
      <p class="field-hint">{{ activeMailType.fields.join(' / ') }}</p>
      <details>
        <summary>新增时间类型</summary>
        <form @submit.prevent="addMailType">
          <label>类型名称<input v-model="draftMailName" maxlength="80" required></label>
          <label v-for="(label, index) in ['小时字段', '分钟字段', '秒字段']" :key="label">{{ label }}
            <input v-model="draftMailFields[index]" required maxlength="128" spellcheck="false">
          </label>
          <button :disabled="!!mode">保存时间类型</button>
          <p v-if="mailTypeError" role="alert">{{ mailTypeError }}</p>
        </form>
      </details>
      <label v-if="activeMailType.id === 'official'">
        <input v-model="officialTest" type="checkbox" :disabled="!!mode">
        启用官网邮件测试服时间模式（official_mail_test_server）
      </label>
      <form class="command-actions" @submit.prevent="open('mail')">
        <label>测试发送延后分钟数（北京时间）
          <input v-model.number="delay" type="number" min="1" max="60" step="1" required>
        </label>
        <button :disabled="!ready || !!mode">修改发送时间并重启邮件任务</button>
      </form>
      <p class="field-hint">先完成测试数据准备和所需的 Redis 操作，再重启邮件任务。测试结束后按正常发送时间恢复配置并重启。</p>
    </div>
    <p v-if="target" class="field-hint">{{ target }} · {{ mode === 'redis' ? 'Redis' : mode === 'mail' ? '邮件任务' : mode === 'shell' ? 'SSH Shell' : '会话已关闭' }}{{ working ? ' · 正在连接' : '' }}</p>
    <pre v-if="mode || output" ref="screen" class="command-output" aria-label="SSH 输出">{{ output }}</pre>
    <div v-show="section === 'commands'" class="command-panel">
      <div class="command-actions">
        <button type="button" @click="openEditor('new')">新增指令集</button>
        <button type="button" @click="openEditor('import')">导入指令集</button>
        <button type="button" :disabled="!selectedSet" @click="openEditor('edit')">编辑指令集</button>
        <button type="button" :disabled="!selectedSet" @click="shareSet">分享指令集</button>
        <button type="button" :disabled="!selectedSet" @click="deleteSet">删除指令集</button>
      </div>
      <label>搜索指令集
        <input v-model="search" type="search" placeholder="按名称或命令搜索">
      </label>
      <label>已保存的指令集
        <select v-model="selectedSet" @change="loadSet">
          <option value="">临时命令</option>
          <option v-for="item in filteredSets" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
      <p v-if="search.trim() && !matchingSets.length" class="field-hint">无匹配指令集</p>
      <form @submit.prevent="sendCommand">
        <label>命令（每行一条）
          <textarea v-model="command" rows="4" spellcheck="false" placeholder="打开 SSH Shell 或 Redis 后发送"></textarea>
        </label>
        <p v-pre class="field-hint">用双花括号添加参数，例如 SREM my_key {{uid}}。</p>
        <label v-for="parameter in parameterNames" :key="parameter">{{ parameter }}
          <input v-model.trim="parameterValues[parameter]" required autocomplete="off">
        </label>
        <button :disabled="!canSend || !command.trim()">发送命令</button>
      </form>
    </div>
    <dialog ref="editor" class="command-dialog" aria-labelledby="command-editor-title">
      <form @submit.prevent="saveSet">
        <h3 id="command-editor-title">{{ editorMode === 'import' ? '导入指令集' : editorMode === 'edit' ? '编辑指令集' : '新增指令集' }}</h3>
        <label v-if="editorMode === 'import'">分享内容
          <textarea v-model="importText" rows="8" required spellcheck="false"></textarea>
        </label>
        <template v-else>
          <label>指令集名称<input v-model.trim="draftName" maxlength="80" required></label>
          <label>命令（每行一条）
            <textarea v-model="draftCommand" rows="8" required spellcheck="false"></textarea>
          </label>
          <p v-pre class="field-hint">用双花括号添加参数，例如 {{uid}}。</p>
        </template>
        <p v-if="dialogError" role="alert">{{ dialogError }}</p>
        <div class="command-actions">
          <button type="button" @click="editor.close()">取消</button>
          <button>{{ editorMode === 'import' ? '导入' : '保存' }}</button>
        </div>
      </form>
    </dialog>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="status" role="status">{{ status }}</p>
  </div>
</template>

<style scoped>
.host-commands { margin-block: 20px; display: grid; gap: 10px; }
.command-panel { display: grid; gap: 10px; }
.host-commands h3, .host-commands p { margin: 0; }
.command-actions { display: flex; flex-wrap: wrap; align-items: end; gap: 8px; }
.command-output { margin: 0; padding: 12px; min-height: 90px; max-height: 360px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; background: #192522; color: #e5f3ee; border-radius: 8px; }
.command-dialog { width: min(560px, calc(100% - 32px)); border: 1px solid var(--line); border-radius: 12px; color: inherit; padding: 20px; }
.command-dialog::backdrop { background: rgb(14 25 20 / 45%); }
.command-dialog form { display: grid; gap: 12px; }
</style>
