<script setup>
import { environmentValue } from "./environmentConfig"
import { computed, nextTick, reactive, ref, watch } from 'vue'
import DeviceInstall from './DeviceInstall.vue'
import AndroidLogs from './AndroidLogs.vue'
import EventInspector from './EventInspector.vue'
import { cachedRef } from './cache'
import { buildDistribution, defaultTestApiTemplates } from './distributionCache'
import HostCommands from './HostCommands.vue'
import { download, request, streamRequest, webUrl, newLocalId, copyText } from './local'
import { parseApiResponse } from './responseParser'
import { parseMysqlConnectionUrl } from './mysqlUrl'

const navigation = [
  { label: '测试与环境', items: [['测试账号与游客链接', '◎'], ['用户后台操作', '⚙'], ['锦标赛造数', '▣'], ['已有账号下注', '▣'], ['环境与参数', '⚙'], ['账号分层', '◇']] },
  { label: '主机与设备', items: [['主机工具', '›_'], ['SSH 私钥', '◇'], ['Android 安装', '↧'], ['Android 日志', '≡'], ['iOS 安装', '↧']] },
  { label: '通用工具', items: [['时间戳工具', '◷'], ['接口响应解析', '{}'], ['Base64 工具', '⇄'], ['埋点核对', '◉'], ['快捷访问', '↗'], ['测试接口', '⇄'], ['SQL 数据模板', '≡']] },
]
const page = cachedRef('page', '测试账号与游客链接')
const timestamp = reactive({ value: '', hours: 0 })
const responseInput = ref('')
const responseCopyStatus = ref('')
const base64Input = ref('')
const base64Result = ref(null)
const base64Error = ref('')
watch(base64Input, () => {
  base64Result.value = null
  base64Error.value = ''
  linkCopyStatus.value = ''
})

function convertBase64(decode) {
  base64Result.value = null
  base64Error.value = ''
  linkCopyStatus.value = ''
  try {
    if (decode) {
      const normalized = base64Input.value.replace(/\s/g, '').replace(/-/g, '+').replace(/_/g, '/')
      const binary = atob(normalized)
      base64Result.value = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true })
        .decode(Uint8Array.from(binary, char => char.charCodeAt(0)))
    } else {
      const bytes = new TextEncoder().encode(base64Input.value)
      base64Result.value = btoa(Array.from(bytes, byte => String.fromCharCode(byte)).join(''))
    }
  } catch {
    base64Error.value = '无法解码，请检查 Base64 格式和 UTF-8 文本编码。'
  }
}

const responseParse = computed(() => {
  if (!responseInput.value.trim()) return { value: null, error: '' }
  try {
    return { value: parseApiResponse(responseInput.value), error: '' }
  } catch (error) {
    return { value: null, error: error.message }
  }
})

async function copyParsedResponse() {
  if (!responseParse.value.value) return
  try {
    await copyText(JSON.stringify(responseParse.value.value.decoded, null, 2))
    responseCopyStatus.value = '已复制解析结果'
  } catch {
    responseCopyStatus.value = '复制失败，请检查浏览器剪贴板权限。'
  }
}
const host = reactive({ id: '', host: '', user: '', port: 22, auth_type: 'key', key_path: '', set_time: '' })
const hostTab = ref('commands')
const hostTabs = [{ id: 'commands', label: 'SSH 命令' }, { id: 'mail', label: '邮件定时' }, { id: 'time', label: '主机时间' }]
const hostBaseSeconds = ref('')
const hostOffsetHours = cachedRef('host-offset-hours', 0)
const copiedHostValue = ref('')
const sshConnections = cachedRef('ssh-connections', [])
const sshKeys = ref([])
const sshKeyName = ref('')
const sshKeyError = ref('')
const sshKeyMessage = ref('')
const sshKeyBusy = ref(false)
const selectedConnection = cachedRef('ssh-selected-connection', '')
const connectionDraft = reactive({ name: '', host: '', user: '', port: 22, auth_type: 'key', key_path: '', secret: '' })
const editingConnectionId = ref('')
const connectionDialogSource = ref('host')
const connectionDialog = ref(null)
const connectionError = ref('')
const choosingKey = ref(false)
const savingConnection = ref(false)
const player = reactive({ charge: 0, withdraw: 0, money: 0, bonus: 0, target: '', channel: 'general', vip: 4 })
const targets = { arbitrage: '套利用户', normal: '普通用户', core: '核心玩家', top: '顶级玩家', net_profit_top: '净利润顶级玩家' }
const results = reactive({})
const errors = reactive({})
const busy = reactive({})
const registration = reactive({ total: 1, parallel: 1, platform: 'android' })
const specifiedRegistrationEmail = reactive({ enabled: false, email: '' })
const registrationFunding = reactive({ enabled: false, amount: 100000 })
const registrationSql = reactive({ enabled: false, template_id: '', uid_parameter: '', parameters: {} })
const registrationSqlSpecs = ref([])
const registrationSqlBusy = ref(false)
const registrationSqlError = ref('')
const grayRegistration = reactive({ email: '', verify_code: '' })
const batch = ref(null)
const tournamentBatch = ref(null)
const copiedTournament = ref(false)
const copiedAccount = ref('')
const copyableAccounts = computed(() => (batch.value?.rows ?? [])
  .filter(row => row.ok && row.response?.data?.user?.id != null && row.email &&
    (!batch.value?.fundPlan || row.fund_status === 'success') &&
    (!batch.value?.sqlPlan || row.sql_status === 'success'))
  .sort((a, b) => a.number - b.number))

function accountCopyLine(row) {
  return [row.response.data.user.id, row.email].join(',')
}

async function copyAccounts(rows, key) {
  if (!rows.length) return
  try {
    await copyText(rows.map(accountCopyLine).join('\n'))
    copiedAccount.value = key
    setTimeout(() => { if (copiedAccount.value === key) copiedAccount.value = '' }, 2000)
  } catch {
    errors.register = '复制失败，请检查浏览器剪贴板权限。'
  }
}
const defaultProfile = {
  name: 'Dev', web: environmentValue("https://web.dev.example.com"), api: environmentValue("https://api.dev.example.com"),
  channel: 'dev', mode: 'dev', host: '', user: '', port: 22, ssh_connection_id: '',
}
const grayProfile = {
  name: '灰度 iOS 合规', web: environmentValue("https://hdweb.dev.example.com"), api: environmentValue("https://hdapi.dev.example.com"),
  channel: environmentValue("ios-web-channel"), mode: 'gray_ios', host: '', user: '', port: 22, ssh_connection_id: '',
}
const grayNoncompliantProfile = {
  name: '灰度（非合规）', web: environmentValue("https://hdweb.dev.example.com"), api: environmentValue("https://hdapi.dev.example.com"),
  channel: 'test', mode: 'gray_noncompliant', host: '', user: '', port: 22, ssh_connection_id: '',
}
const productionProfile = {
  name: '正式服', web: environmentValue("https://web.prod.example.com"), api: environmentValue("https://api.prod.example.com"),
  channel: environmentValue("production-channel"), mode: 'production', host: '', user: '', port: 22, ssh_connection_id: '',
}
const profileKey = 'test-tool-environments'
let storedProfiles
try {
  const saved = JSON.parse(localStorage.getItem(profileKey))
  if (Array.isArray(saved?.profiles) && saved.profiles[saved.selected]) storedProfiles = saved
} catch {
  // Use the bundled Dev profile if saved settings cannot be read.
}
const savedProfiles = storedProfiles?.profiles ?? [defaultProfile]
const migratedProfiles = savedProfiles.map(profile =>
  ['gray_ios', 'gray_noncompliant'].includes(profile.mode) &&
  profile.web === environmentValue("https://hdweb.dev.example.com") && profile.api === environmentValue("https://api.dev.example.com")
    ? { ...profile, api: environmentValue("https://hdapi.dev.example.com") } : profile)
const profiles = ref([...migratedProfiles, ...[grayProfile, grayNoncompliantProfile, productionProfile]
  .filter(builtin => !migratedProfiles.some(profile => profile.mode === builtin.mode))])
const selectedProfile = ref(storedProfiles?.selected ?? 0)
if (!profiles.value[selectedProfile.value].ssh_connection_id && !profiles.value[selectedProfile.value].host &&
    sshConnections.value.some(item => item.id === selectedConnection.value)) {
  profiles.value[selectedProfile.value] = {
    ...profiles.value[selectedProfile.value], ssh_connection_id: selectedConnection.value,
  }
  localStorage.setItem(profileKey, JSON.stringify({ profiles: profiles.value, selected: selectedProfile.value }))
}
if (storedProfiles && migratedProfiles.some((profile, index) => profile !== savedProfiles[index])) {
  try {
    localStorage.setItem(profileKey, JSON.stringify({ profiles: profiles.value, selected: selectedProfile.value }))
  } catch {
    // The corrected profile still works for this browser session.
  }
}
const currentProfile = computed(() => profiles.value[selectedProfile.value])
const profileDraft = reactive({ ...currentProfile.value })
const editingProfile = ref(selectedProfile.value)
const profileError = ref('')
const profileFields = {
  name: '环境名称', web: '网页 HTTPS 域名', api: '接口 HTTPS 域名',
  channel: '渠道',
}
const switchingDisabled = computed(() => busy.register || busy.guest || busy.host || busy.sqlExecute || busy.sqlDb || busy.tournament || busy.existingSpin)

function editProfile(index) {
  profileError.value = ''
  editingProfile.value = index
  const existing = profiles.value[index]
  const matching = existing && sshConnections.value.find(item =>
    item.host === existing.host && item.user === existing.user && Number(item.port) === Number(existing.port))
  Object.assign(profileDraft, existing ? {
    ...existing, mode: existing.mode || 'dev', ssh_connection_id: existing.ssh_connection_id || matching?.id || '',
  } : {
    name: '', web: '', api: '', channel: '', mode: 'dev', host: '', user: '', port: 22, ssh_connection_id: '',
  })
}

async function saveProfile() {
  profileError.value = ''
  const profile = Object.fromEntries(Object.entries(profileDraft).map(([key, value]) => [
    key, typeof value === 'string' ? value.trim() : value,
  ]))
  if (!profile.name) return
  if (![profile.web, profile.api].every(value => /^https:\/\/[a-z0-9.-]+(?::[0-9]+)?\/?$/i.test(value) && webUrl(value))) {
    profileError.value = '网页和接口地址必须是 HTTPS 域名，可带端口。'
    return
  }
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(profile.channel)) {
    profileError.value = '渠道只支持字母、数字、下划线和短横线。'
    return
  }
  if (!['dev', 'gray_ios', 'gray_noncompliant', 'production'].includes(profile.mode)) {
    profileError.value = '请选择有效的链接类型。'
    return
  }
  profile.web = new URL(profile.web).origin
  profile.api = new URL(profile.api).origin
  const connection = sshConnections.value.find(item => item.id === profile.ssh_connection_id)
  Object.assign(profile, { host: connection?.host || '', user: connection?.user || '', port: connection?.port || 22 })
  const index = editingProfile.value < 0 ? profiles.value.length : editingProfile.value
  const previousKey = profiles.value[index] ? `${index}:${profiles.value[index].name}` : ''
  const nextKey = `${index}:${profile.name}`
  let copiedCredentials = null
  if (previousKey && previousKey !== nextKey) {
    try {
      copiedCredentials = await request('environment/credentials/copy', { source: previousKey, target: nextKey })
    } catch (error) {
      profileError.value = `环境名称未保存：${error.message}`
      return
    }
  }
  const updated = [...profiles.value]
  updated[index] = profile
  try {
    localStorage.setItem(profileKey, JSON.stringify({ profiles: updated, selected: index }))
  } catch {
    profileError.value = '浏览器无法保存环境配置。'
    return
  }
  profiles.value = updated
  if (previousKey && previousKey !== nextKey) {
    for (const [settings, credential] of [[sqlDatabaseConfigs, 'database'], [tournamentConfigs, 'backend'], [existingSpinConfigs, '']]) {
      if (settings.value[previousKey]) {
        const saved = { ...settings.value[previousKey] }
        if (credential) saved.password_saved = Boolean(copiedCredentials?.[credential])
        settings.value = { ...settings.value, [nextKey]: saved }
      }
    }
    if (existingSpinConfigs.value[nextKey]) Object.assign(existingSpinWorkflow, existingSpinConfigs.value[nextKey])
  }
  selectedProfile.value = index
  editProfile(index)
  return index
}

watch(currentProfile, profile => {
  const linked = sshConnections.value.find(item => item.id === profile.ssh_connection_id)
  const matching = linked || sshConnections.value.find(item =>
    item.host === profile.host && item.user === profile.user && Number(item.port) === Number(profile.port))
  selectedConnection.value = matching?.id || ''
  if (matching) selectConnection()
  else Object.assign(host, { id: '', host: profile.host || '', user: profile.user || '', port: profile.port || 22,
    auth_type: 'key', key_path: '', set_time: '' })
  editProfile(selectedProfile.value)
  for (const section of ['register', 'guest', 'host', 'sql', 'sqlExecute', 'sqlDb', 'tournament', 'existingSpin']) {
    results[section] = null
    errors[section] = ''
  }
  batch.value = null
  tournamentBatch.value = null
}, { immediate: true })

function selectConnection(persist = false) {
  const saved = sshConnections.value.find(item => item.id === selectedConnection.value)
  if (saved) {
    Object.assign(host, { id: saved.id, host: saved.host, user: saved.user, port: saved.port,
      auth_type: saved.auth_type || 'key', key_path: saved.key_path || '' })
  } else {
    Object.assign(host, { id: '', host: '', user: '', port: 22, auth_type: 'key', key_path: '' })
  }
  connectionError.value = ''
  if (persist && currentProfile.value) {
    const updated = [...profiles.value]
    updated[selectedProfile.value] = {
      ...currentProfile.value, ssh_connection_id: saved?.id || '',
      host: saved?.host || '', user: saved?.user || '', port: saved?.port || 22,
    }
    profiles.value = updated
    localStorage.setItem(profileKey, JSON.stringify({ profiles: updated, selected: selectedProfile.value }))
  }
}

function openConnectionDialog(create = false, source = 'host') {
  void loadSshKeys()
  connectionDialogSource.value = source
  const connectionId = source === 'sql' ? sqlDatabaseDraft.ssh_connection_id
    : source === 'environment' ? profileDraft.ssh_connection_id : selectedConnection.value
  const saved = create ? null : sshConnections.value.find(item => item.id === connectionId)
  editingConnectionId.value = saved?.id ?? ''
  const imported = source === 'sql' && create ? sqlImportedSsh.value : null
  Object.assign(connectionDraft, saved ?? {
    name: imported ? `${imported.user}@${imported.host}` : '',
    host: imported?.host || '', user: imported?.user || '', port: imported?.port || 22,
    auth_type: imported?.auth_type || 'key', key_path: '',
  })
  connectionDraft.auth_type ||= 'key'
  connectionDraft.secret = ''
  connectionError.value = ''
  connectionDialog.value.showModal()
}

async function importConnectionKey(event) {
  const input = event.target
  const file = input.files?.[0]
  if (!file || choosingKey.value) return
  choosingKey.value = true
  connectionError.value = ''
  try {
    if (file.size < 1 || file.size > 64 * 1024) throw new Error('SSH 私钥文件大小必须在 1 到 65536 字节之间。')
    const { path } = await request('host/import-key?name=' + encodeURIComponent(file.name), {}, file)
    connectionDraft.key_path = path
    await loadSshKeys()
  } catch (error) {
    connectionError.value = error.message
  } finally {
    input.value = ''
    choosingKey.value = false
  }
}

async function loadSshKeys() {
  try {
    sshKeys.value = (await request('host/keys/list')).keys
    sshKeyError.value = ''
  } catch (error) {
    sshKeyError.value = error.message
  }
}

watch(page, active => { if (active === 'SSH 私钥') void loadSshKeys() }, { immediate: true })

async function importSharedKey(event) {
  const input = event.target
  const file = input.files?.[0]
  if (!file || sshKeyBusy.value) return
  sshKeyBusy.value = true
  sshKeyError.value = ''
  sshKeyMessage.value = ''
  try {
    if (file.size < 1 || file.size > 64 * 1024) throw new Error('SSH 私钥文件大小必须在 1 到 65536 字节之间。')
    const name = sshKeyName.value.trim() || file.name
    const imported = await request('host/import-key?name=' + encodeURIComponent(name), {}, file)
    await loadSshKeys()
    sshKeyMessage.value = `已导入“${imported.name}”，可在 SSH 连接中选用。`
    sshKeyName.value = ''
  } catch (error) {
    sshKeyError.value = error.message
  } finally {
    input.value = ''
    sshKeyBusy.value = false
  }
}

function selectSharedKey(event) {
  connectionDraft.key_path = sshKeys.value.find(key => key.id === event.target.value)?.path || ''
}

async function deleteSharedKey(key) {
  if (sshKeyBusy.value) return
  const used = sshConnections.value.filter(connection => connection.key_path === key.path)
  if (used.length && !window.confirm(`“${key.name}”正被 ${used.length} 个 SSH 连接使用。删除后这些连接将无法使用该私钥，确定删除吗？`)) return
  sshKeyBusy.value = true
  sshKeyError.value = ''
  sshKeyMessage.value = ''
  try {
    await request('host/keys/delete', { id: key.id })
    sshKeys.value = sshKeys.value.filter(item => item.id !== key.id)
    sshKeyMessage.value = `已删除“${key.name}”。`
  } catch (error) {
    sshKeyError.value = error.message
  } finally {
    sshKeyBusy.value = false
  }
}

async function saveConnection() {
  if (savingConnection.value) return
  const name = connectionDraft.name.trim()
  if (!name || !/^[A-Za-z0-9][A-Za-z0-9.:-]*$/.test(connectionDraft.host.trim()) ||
      !/^[A-Za-z0-9_][A-Za-z0-9_.-]*$/.test(connectionDraft.user.trim()) ||
      !Number.isInteger(Number(connectionDraft.port)) ||
      Number(connectionDraft.port) < 1 || Number(connectionDraft.port) > 65535) {
    connectionError.value = '请填写连接名称、主机、SSH 用户和有效端口。'
    return
  }
  const previous = sshConnections.value.find(item => item.id === editingConnectionId.value)
  const authType = connectionDraft.auth_type
  const keyPath = connectionDraft.key_path.trim().replace(/^"(.*)"$/, '$1')
  if (authType === 'key' && !keyPath) {
    connectionError.value = '请选择 SSH 私钥文件。'
    return
  }
  if (authType === 'password' && !connectionDraft.secret && previous?.auth_type !== 'password') {
    connectionError.value = '请输入 SSH 密码。'
    return
  }
  const saved = {
    id: editingConnectionId.value || newLocalId(), name,
    host: connectionDraft.host.trim(), user: connectionDraft.user.trim(), port: Number(connectionDraft.port),
    auth_type: authType, key_path: authType === 'key' ? keyPath : '',
  }
  savingConnection.value = true
  connectionError.value = ''
  try {
    if (connectionDraft.secret) {
      await request('host/credential', { action: 'save', id: saved.id, secret: connectionDraft.secret })
    } else if (previous && (previous.auth_type || 'key') !== authType) {
      await request('host/credential', { action: 'delete', id: saved.id })
    }
  } catch (error) {
    connectionError.value = error.message
    savingConnection.value = false
    return
  }
  const updated = sshConnections.value.filter(item => item.id !== saved.id)
  updated.push(saved)
  sshConnections.value = updated
  if (connectionDialogSource.value === 'sql') {
    sqlDatabaseDraft.ssh_connection_id = saved.id
    sqlImportedSsh.value = null
    sqlDatabaseNotice.value = 'SSH 连接已保存并选中，请继续填写数据库信息。'
  } else if (connectionDialogSource.value === 'environment') {
    profileDraft.ssh_connection_id = saved.id
  } else {
    selectedConnection.value = saved.id
    selectConnection(true)
  }
  connectionDraft.secret = ''
  connectionDialog.value.close()
  savingConnection.value = false
}

async function deleteConnection() {
  if (savingConnection.value) return
  const deletedId = editingConnectionId.value
  if (!deletedId) return
  savingConnection.value = true
  try {
    await request('host/credential', { action: 'delete', id: deletedId })
  } catch (error) {
    connectionError.value = error.message
    savingConnection.value = false
    return
  }
  sshConnections.value = sshConnections.value.filter(item => item.id !== deletedId)
  if (selectedConnection.value === deletedId) {
    selectedConnection.value = ''
    selectConnection()
  }
  if (sqlDatabaseDraft.ssh_connection_id === deletedId) {
    sqlDatabaseDraft.ssh_connection_id = ''
    sqlDatabaseNotice.value = 'SSH 连接已删除，请新增或选择其他连接。'
  }
  if (profileDraft.ssh_connection_id === deletedId) profileDraft.ssh_connection_id = ''
  const updatedProfiles = profiles.value.map(profile => profile.ssh_connection_id === deletedId
    ? { ...profile, ssh_connection_id: '', host: '', user: '', port: 22 } : profile)
  profiles.value = updatedProfiles
  localStorage.setItem(profileKey, JSON.stringify({ profiles: updatedProfiles, selected: selectedProfile.value }))
  connectionDraft.secret = ''
  connectionDialog.value.close()
  savingConnection.value = false
}

if (selectedConnection.value && sshConnections.value.some(item => item.id === selectedConnection.value)) {
  selectConnection()
}

watch(selectedProfile, selected => {
  try {
    localStorage.setItem(profileKey, JSON.stringify({ profiles: profiles.value, selected }))
  } catch {
    // Switching still works for the current session.
  }
})
const timeLabels = {
  epoch_seconds: 'Unix 秒', epoch_milliseconds: 'Unix 毫秒', local_time: '本地时间',
  utc_time: 'UTC', utc_plus_8: 'UTC+8', utc_minus_8: 'UTC-8', iso_8601: 'ISO 8601', relative: '相对时间',
}

function clockRows(epoch) {
  if (epoch === undefined || epoch === null || !Number.isFinite(Number(epoch))) return []
  return [['UTC', 0], ['UTC+8', 8], ['UTC-8', -8]].map(([label, offset]) => ({
    label,
    value: new Date((Number(epoch) + offset * 3600) * 1000).toISOString().slice(0, 19).replace('T', ' '),
  }))
}

const serverClockRows = computed(() => clockRows(results.host?.epoch_seconds))
const targetClockRows = computed(() => /^\d{1,10}$/.test(host.set_time.trim())
  ? clockRows(Number(host.set_time.trim())) : [])

async function copyTimeValue(value, key, section = 'host') {
  try {
    await copyText(String(value))
    copiedHostValue.value = key
    setTimeout(() => { if (copiedHostValue.value === key) copiedHostValue.value = '' }, 2000)
  } catch {
    errors[section] = '复制失败，请选中内容后手动复制。'
  }
}

async function run(section, action) {
  busy[section] = true
  errors[section] = ''
  results[section] = null
  try {
    results[section] = await action()
  } catch (error) {
    errors[section] = error.message
  } finally {
    busy[section] = false
  }
}

async function registerBatch() {
  if (busy.register) return
  const singleAccount = currentProfile.value.mode === 'gray_ios' || specifiedRegistrationEmail.enabled
  const total = singleAccount ? 1 : registration.total
  const parallel = singleAccount ? 1 : registration.parallel
  if (!Number.isSafeInteger(total) || total < 1 || !Number.isInteger(parallel) || parallel < 1 || parallel > 5) {
    errors.register = '请输入正整数注册数量，并选择 1 到 5 路并发。'
    return
  }
  if (currentProfile.value.mode !== 'gray_ios' && specifiedRegistrationEmail.enabled && !specifiedRegistrationEmail.email.trim()) {
    errors.register = '请填写要注册的指定邮箱。'
    return
  }
  if (currentProfile.value.mode === 'gray_ios') {
    if (!grayRegistration.email.trim() || !grayRegistration.verify_code.trim()) {
      errors.register = '灰度注册接口要求邮箱和该邮箱收到的验证码。'
      return
    }
  }
  const profile = { ...currentProfile.value, platform: registration.platform, ...(currentProfile.value.mode === 'gray_ios'
    ? { email: grayRegistration.email.trim(), verify_code: grayRegistration.verify_code.trim() }
    : specifiedRegistrationEmail.enabled ? { email: specifiedRegistrationEmail.email.trim() } : {}) }
  busy.register = true
  errors.register = ''
  try {
    let fundPlan = null
    if (registrationFunding.enabled) {
      const amount = registrationFunding.amount
      if (!Number.isSafeInteger(amount) || amount < 1 || amount > 100000000) {
        throw new Error('加钱金额请输入 1 到 1 亿之间的整数（单位：分）。')
      }
      const config = tournamentConfig.value
      if (!config) throw new Error('请先配置当前环境的后台加钱接口和账号。')
      const workflow = Object.fromEntries(['fund_url', 'login_url', 'captcha_url', 'admin_user', 'fund_success_code']
        .map(key => [key, config[key]]))
      workflow.auto_approve_funding = true
      fundPlan = { api: profile.api, environment: tournamentKey.value, workflow, amount,
        environmentName: profile.name }
      await request('test-account/funding-check', fundPlan)
    }
    let sqlPlan = null
    if (registrationSql.enabled) {
      const template = registrationSqlTemplate.value
      if (!template) throw new Error('请选择要执行的 SQL 模板。')
      const specs = (await request('sql', { sql: template.sql })).parameters
      const uidParameter = registrationSql.uid_parameter
      if (!specs.some(item => item.name === uidParameter)) throw new Error('请选择接收新账号 UID 的 SQL 参数。')
      const values = Object.fromEntries(specs.filter(item => item.name !== uidParameter)
        .map(item => [item.name, String(registrationSql.parameters[item.name] ?? '')]))
      const connection = sqlDatabasePayload()
      await request('sql', { sql: template.sql, parameters: { ...values, [uidParameter]: '1' } })
      await request('sql/database/test', connection)
      sqlPlan = { connection, environmentName: profile.name, sql: template.sql,
        title: template.title, uidParameter, values }
    }
    if ((fundPlan || sqlPlan) && !window.confirm(
      `在“${profile.name}”注册 ${total} 个账号` +
      (fundPlan ? `，每个成功账号后台加钱 ${fundPlan.amount} 分` : '') +
      (sqlPlan ? `，再执行 SQL 模板“${sqlPlan.title}”（数据库：${sqlPlan.connection.database.name}）` : '') + '？')) return
    const task = reactive({ total, completed: 0, rows: [], succeeded: 0,
      funded: 0, sqlSucceeded: 0, fundPlan, sqlPlan })
    batch.value = task
    copiedAccount.value = ''
    let next = 0

    async function worker() {
      while (next < total) {
        const number = ++next
        try {
          const result = await request('test-account/register', profile)
          const ok = result.status >= 200 && result.status < 300 && result.response?.code === 1
          const row = reactive({ number, ok, ...result,
            fund_status: fundPlan ? 'skipped' : '', sql_status: sqlPlan ? 'skipped' : '' })
          task.rows.push(row)
          if (ok) {
            task.succeeded++
            const funded = !fundPlan || await executeRegistrationFunding(row, task)
            if (sqlPlan) {
              if (funded) await executeRegistrationSql(row, task)
              else row.sql_status = 'waiting'
            }
          }
        } catch (error) {
          task.rows.push({ number, error: error.message,
            fund_status: fundPlan ? 'skipped' : '', sql_status: sqlPlan ? 'skipped' : '' })
        } finally {
          task.completed++
        }
      }
    }

    await Promise.all(Array.from({ length: Math.min(total, parallel) }, worker))
  } catch (error) {
    errors.register = error.message
  } finally {
    busy.register = false
  }
}

async function executeRegistrationFunding(row, task) {
  const uid = Number(row.response?.data?.user?.id)
  if (!Number.isSafeInteger(uid) || uid <= 0) {
    row.fund_status = 'error'
    row.fund_error = '注册响应没有有效 UID，加钱未执行。'
    return false
  }
  row.fund_status = 'running'
  row.fund_error = ''
  try {
    const result = await request('test-account/fund', { ...task.fundPlan, uid })
    if (result.pending) {
      row.fund_status = 'pending'
      row.fund_error = result.pending
      return false
    }
    row.fund_status = 'success'
    task.funded++
    return true
  } catch (error) {
    row.fund_status = 'error'
    row.fund_error = error.message
    return false
  }
}

async function retryRegistrationFunding(row) {
  const task = batch.value
  if (!task?.fundPlan || row.fund_status !== 'error' || busy.register) return
  if (task.fundPlan.environment !== tournamentKey.value) {
    errors.register = `请切回“${task.fundPlan.environmentName}”环境后重试加钱。`
    return
  }
  errors.register = ''
  if (await executeRegistrationFunding(row, task) && task.sqlPlan && row.sql_status === 'waiting') {
    await executeRegistrationSql(row, task)
  }
}

async function executeRegistrationSql(row, task) {
  const plan = task.sqlPlan
  const uid = Number(row.response?.data?.user?.id)
  if (!Number.isSafeInteger(uid) || uid <= 0) {
    row.sql_status = 'error'
    row.sql_error = '注册响应没有有效 UID，SQL 未执行。'
    return
  }
  row.sql_status = 'running'
  row.sql_error = ''
  try {
    const result = await request('sql/execute', {
      ...plan.connection, sql: plan.sql,
      parameters: { ...plan.values, [plan.uidParameter]: String(uid) }, confirmed: true,
    })
    row.sql_status = 'success'
    row.sql_summary = `${result.statements} 条语句，影响 ${result.affected_rows} 行`
    task.sqlSucceeded++
  } catch (error) {
    row.sql_status = 'error'
    row.sql_error = error.message
  }
}

async function retryRegistrationSql(row) {
  if (!batch.value?.sqlPlan || row.sql_status !== 'error' || busy.register) return
  if (batch.value.sqlPlan.connection.environment !== sqlDatabaseKey.value) {
    errors.register = `请切回“${batch.value.sqlPlan.environmentName}”环境后重试 SQL。`
    return
  }
  errors.register = ''
  await executeRegistrationSql(row, batch.value)
}

const quickLinks = cachedRef('links', [])
quickLinks.value = quickLinks.value.filter(item => item.id !== 'dev-email-get-code' &&
  !(item.category === '测试机接口' && item.url === environmentValue("https://api.dev.example.com/v1/demo/get_code?email=Zyy001%40cc.cc&t=0")))
const testApis = cachedRef('test-api-templates', defaultTestApiTemplates)
const isTestApi = computed(() => page.value === '测试接口')
const links = computed({
  get: () => isTestApi.value ? testApis.value : quickLinks.value,
  set: value => { if (isTestApi.value) testApis.value = value; else quickLinks.value = value },
})
const selectedApiId = ref('')
const selectedApi = computed(() => visibleLinks.value.find(item => item.id === selectedApiId.value))
const apiParameters = ref({})
const apiMethod = computed(() => selectedApi.value?.method === 'POST' ? 'POST' : 'GET')
const apiRequestFields = computed(() => {
  const fields = selectedApi.value?.fields ?? []
  if (fields.some(field => field.runtime !== false && !String(apiParameters.value[field.key] ?? '').trim())) return null
  return Object.fromEntries(fields.map(field => [
    field.key, field.runtime === false ? field.value : apiParameters.value[field.key],
  ]))
})
const apiRequestUrl = computed(() => {
  const base = webUrl(currentProfile.value.api)
  if (!base || !selectedApi.value || !apiRequestFields.value) return ''
  const url = new URL(selectedApi.value.url, base)
  if (apiMethod.value === 'GET') {
    for (const [key, value] of Object.entries(apiRequestFields.value)) url.searchParams.set(key, value)
  }
  return url.href
})
const apiRequestBody = computed(() => apiMethod.value === 'POST' && apiRequestUrl.value
  ? JSON.stringify(apiRequestFields.value, null, 2) : '')
const apiSending = ref(false)
const apiResponse = ref(null)
const apiSendError = ref('')
const formattedApiResponse = computed(() => {
  const body = apiResponse.value?.body ?? ''
  try { return JSON.stringify(JSON.parse(body), null, 2) }
  catch { return body }
})

async function sendApiRequest() {
  if (!apiRequestUrl.value || apiSending.value) return
  const url = new URL(apiRequestUrl.value)
  const method = apiMethod.value
  apiSending.value = true
  apiResponse.value = null
  apiSendError.value = ''
  try {
    if ([environmentValue("https://api.dev.example.com"), environmentValue("https://hdapi.dev.example.com"), environmentValue("https://api.prod.example.com")].includes(url.origin)) {
      apiResponse.value = await request('test-interface/send', {
        origin: url.origin, path: url.pathname, method, parameters: apiRequestFields.value,
      })
    } else {
      const options = method === 'POST' ? {
        headers: { 'Content-Type': 'application/json' }, body: apiRequestBody.value,
      } : {}
      const response = await fetch(url, { ...options, method, redirect: 'error', signal: AbortSignal.timeout(15000) })
      apiResponse.value = { status: response.status, body: await response.text() }
    }
  } catch (error) {
    apiSendError.value = error.message
  } finally {
    apiSending.value = false
  }
}

const link = reactive({ title: '', url: '', category: '', method: 'GET', fields: [] })
const editingLink = ref('')
const linkDialog = ref(null)
const linkImportInput = ref(null)
const linkCopyStatus = ref('')
const search = ref('')
watch(isTestApi, () => { search.value = ''; linkCopyStatus.value = '' })
const visibleLinks = computed(() => links.value
  .filter(item => [item.title, item.category, item.url, ...(item.fields ?? []).map(field => field.key)]
    .join(' ').toLowerCase().includes(search.value.toLowerCase()))
  .sort((a, b) => Number(b.pinned) - Number(a.pinned)))

watch(selectedApi, item => {
  apiParameters.value = Object.fromEntries((item?.fields ?? []).map(field => [field.key, field.value]))
}, { deep: true })

function editLink(item) {
  editingLink.value = item?.id ?? ''
  Object.assign(link, {
    title: item?.title ?? '', url: item?.url ?? '', category: item?.category ?? '',
    method: item?.method === 'POST' ? 'POST' : 'GET',
    fields: (item?.fields ?? []).map(field => ({ ...field })),
  })
  errors.links = ''
}

function openLinkDialog(item) {
  editLink(item)
  linkDialog.value.showModal()
}

function parseTestApiPath(value) {
  const [path, query] = value.trim().split(/\?(.*)/s)
  if (!/^\/(?!\/)[A-Za-z0-9._~/%-]+$/.test(path) || !query || query.includes('#')) return false
  const fields = new Map(link.fields.map(field => [field.key.trim(), field]))
  for (const [key, value] of new URLSearchParams(query)) {
    if (!key.trim()) continue
    if (!fields.has(key.trim())) fields.set(key.trim(), { key: key.trim(), value, runtime: true })
  }
  link.url = path
  link.fields = [...fields.values()]
  errors.links = ''
  return true
}

function pasteTestApiPath(event) {
  const value = event.clipboardData?.getData('text') || ''
  if (parseTestApiPath(value)) event.preventDefault()
}

function saveLink() {
  if (isTestApi.value && link.url.includes('?')) parseTestApiPath(link.url)
  const path = link.url.trim()
  const url = isTestApi.value ? (/^\/(?!\/)[A-Za-z0-9._~/%-]+$/.test(path) ? path : '') : webUrl(path)
  if (!url || !link.title.trim()) {
    errors.links = isTestApi.value ? '请输入名称及接口路径，例如 /v1/demo/get_code。' : '请输入名称和 HTTP 或 HTTPS 地址'
    return
  }
  const fields = link.fields.map(({ key, value, runtime }) => ({
    key: key.trim(), value, ...(isTestApi.value ? { runtime: runtime !== false } : {}),
  }))
  if (fields.some(field => !field.key) || new Set(fields.map(field => field.key)).size !== fields.length) {
    errors.links = '请输入字段名，同一链接的字段名不能重复。'
    return
  }
  const saved = { title: link.title.trim(), url, category: link.category.trim(), fields, ...(isTestApi.value ? { method: link.method } : {}) }
  const existing = links.value.find(item => item.id === editingLink.value)
  const id = existing?.id || newLocalId()
  if (existing) Object.assign(existing, saved)
  else links.value.push({ ...saved, id, pinned: false })
  if (isTestApi.value) selectedApiId.value = id
  search.value = ''
  linkDialog.value.close()
  editLink()
}

async function copyLinkValue(value, label) {
  linkCopyStatus.value = ''
  try {
    await copyText(value)
    linkCopyStatus.value = `已复制「${label}」`
  } catch {
    linkCopyStatus.value = `「${label}」复制失败，请检查浏览器的剪贴板权限。`
  }
}

function importLinks(event) {
  const file = event.target.files[0]
  event.target.value = ''
  if (!file) return
  return run('links', async () => {
    const { links: items } = readConfig(await file.text())
    if (!Array.isArray(items) || items.some(item => !item?.link_id || !item?.name || !webUrl(item.url))) {
      throw new Error('需要包含有效 links 数组的快捷访问 JSON')
    }
    const merged = new Map(links.value.map(item => [item.id, item]))
    for (const item of items) {
      const fields = item.fields === undefined ? merged.get(item.link_id)?.fields ?? [] : item.fields
      if (!Array.isArray(fields) || fields.some(field =>
        typeof field?.key !== 'string' || !field.key.trim() || typeof field.value !== 'string'
      ) || new Set(fields.map(field => field.key.trim())).size !== fields.length) {
        throw new Error('链接字段必须包含唯一的字段名和文本值')
      }
      merged.set(item.link_id, {
        id: item.link_id, title: item.name, url: webUrl(item.url),
        category: String(item.category ?? ''), pinned: Boolean(item.is_top),
        fields: fields.map(({ key, value }) => ({ key: key.trim(), value })),
      })
    }
    links.value = [...merged.values()]
  })
}

function exportLinks() {
  const items = links.value.map(({ id, title, url, category, pinned, fields = [] }) => ({
    link_id: id, name: title, url, category, is_top: pinned, fields,
  }))
  download('quick_access.json', JSON.stringify({ links: items }, null, 2))
}

async function readHostTime() {
  return run('host', async () => {
    const result = await request('host/time', { ...host, set_time: '' })
    hostBaseSeconds.value = String(result.epoch_seconds)
    if (!host.set_time.trim()) host.set_time = String(result.epoch_seconds)
    return result
  })
}

function fillCurrentTime() {
  const seconds = String(Math.floor(Date.now() / 1000))
  hostBaseSeconds.value = seconds
  host.set_time = seconds
  errors.host = ''
}

function useServerTime() {
  const seconds = String(results.host.epoch_seconds)
  hostBaseSeconds.value = seconds
  host.set_time = seconds
  errors.host = ''
}

function generateOffsetTime() {
  const base = hostBaseSeconds.value.trim()
  const hoursText = String(hostOffsetHours.value).trim()
  const hours = Number(hoursText)
  if (!/^\d{1,10}$/.test(base) || !hoursText || !Number.isFinite(hours)) {
    errors.host = '请填写有效的基准秒时间戳和偏移小时数。'
    return
  }
  const seconds = Number(base) + Math.round(hours * 3600)
  if (!Number.isSafeInteger(seconds) || seconds < 0 || seconds > 9999999999) {
    errors.host = '偏移后的秒时间戳超出可用范围。'
    return
  }
  host.set_time = String(seconds)
  errors.host = ''
}

function changeHostTime(useCurrent = false) {
  const target = useCurrent ? 'now' : host.set_time.trim()
  if (!host.host.trim() || !host.user.trim() || !target) {
    errors.host = '请填写主机、SSH 用户和目标时间'
    return
  }
  if (!useCurrent && /^\d{11,}$/.test(target)) {
    errors.host = '这里需要秒时间戳，通常为 10 位；请勿输入毫秒时间戳。'
    return
  }
  const description = useCurrent ? '本机当前时间' : target
  if (window.confirm(`将 ${host.host} 的系统时间修改为 ${description}？`)) {
    return run('host', () => request('host/time', { ...host, set_time: target }))
  }
}

function readConfig(value) {
  const parsed = JSON.parse(value)
  if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') {
    throw new Error('配置必须是 JSON 对象')
  }
  return parsed
}

const environmentNotice = ref('')
const environmentImportBusy = ref(false)

const distributionBusy = ref(false)
const distributionNotice = ref('')
const distributionError = ref('')

async function packageDistribution() {
  if (distributionBusy.value) return
  distributionBusy.value = true
  distributionNotice.value = ''
  distributionError.value = ''
  try {
    const { path, unverifiedConnections } = await buildDistribution()
    distributionNotice.value = '已生成 ' + path
    if (unverifiedConnections.length) {
      distributionNotice.value += '。以下 SSH 连接已原样打包，本机未能验证其凭据：' + unverifiedConnections.join('、')
    }
  } catch (error) {
    distributionError.value = error.message
  } finally {
    distributionBusy.value = false
  }
}

function exportEnvironment() {
  const profile = currentProfile.value
  const database = sqlDatabaseConfig.value || null
  const connectionIds = [profile.ssh_connection_id, database?.ssh_connection_id].filter(Boolean)
  const ssh_connections = sshConnections.value.filter(item => connectionIds.includes(item.id))
    .map(({ id, name, host, user, port, auth_type }) => ({ id, name, host, user, port, auth_type }))
  const withoutPassword = item => item ? { ...item, password_saved: false } : null
  download(`${profile.name}-environment.json`, JSON.stringify({
    type: 'test-tools-environment', version: 1,
    profile: { ...profile, host: '', user: '', port: 22 },
    ssh_connections, database: withoutPassword(database),
    backend: withoutPassword(tournamentConfigs.value[tournamentKey.value]),
    spin: existingSpinConfigs.value[tournamentKey.value] || null,
  }, null, 2))
}

async function importEnvironment(event) {
  const input = event.target
  const file = input.files?.[0]
  input.value = ''
  if (!file || environmentImportBusy.value) return
  environmentImportBusy.value = true
  environmentNotice.value = ''
  profileError.value = ''
  try {
    const bundle = readConfig(await file.text())
    if (bundle.type !== 'test-tools-environment' || bundle.version !== 1 ||
        !bundle.profile || typeof bundle.profile !== 'object') {
      throw new Error('请选择本工具导出的环境配置文件。')
    }
    const importedConnections = Array.isArray(bundle.ssh_connections) ? bundle.ssh_connections : []
    const connectionMap = {}
    const updatedConnections = [...sshConnections.value]
    for (const item of importedConnections) {
      if (!item?.id || !item.host || !item.user || !Number.isInteger(Number(item.port))) continue
      let saved = updatedConnections.find(connection => connection.host === item.host &&
        connection.user === item.user && Number(connection.port) === Number(item.port) &&
        (connection.auth_type || 'key') === (item.auth_type || 'key'))
      if (!saved) {
        saved = { id: newLocalId(), name: item.name || `${item.user}@${item.host}`,
          host: item.host, user: item.user, port: Number(item.port),
          auth_type: item.auth_type === 'password' ? 'password' : 'key', key_path: '' }
        updatedConnections.push(saved)
      }
      connectionMap[item.id] = saved.id
    }
    const importedProfile = bundle.profile
    Object.assign(profileDraft, {
      ...currentProfile.value,
      name: String(importedProfile.name || ''), web: String(importedProfile.web || ''),
      api: String(importedProfile.api || ''), channel: String(importedProfile.channel || ''),
      mode: String(importedProfile.mode || ''),
      ssh_connection_id: connectionMap[importedProfile.ssh_connection_id] || '',
    })
    editingProfile.value = selectedProfile.value
    const index = await saveProfile()
    if (index == null) throw new Error(profileError.value || '环境导入失败。')
    sshConnections.value = updatedConnections
    const key = `${index}:${profiles.value[index].name}`
    if (bundle.database && typeof bundle.database === 'object' && !Array.isArray(bundle.database)) {
      sqlDatabaseConfigs.value = { ...sqlDatabaseConfigs.value, [key]: {
        ...bundle.database, ssh_connection_id: connectionMap[bundle.database.ssh_connection_id] || '',
        password_saved: false,
      } }
    }
    if (bundle.backend && typeof bundle.backend === 'object' && !Array.isArray(bundle.backend)) {
      tournamentConfigs.value = { ...tournamentConfigs.value,
        [key]: { ...bundle.backend, password_saved: false } }
    }
    if (bundle.spin && typeof bundle.spin === 'object' && !Array.isArray(bundle.spin)) {
      existingSpinConfigs.value = { ...existingSpinConfigs.value, [key]: bundle.spin }
      Object.assign(existingSpinWorkflow, bundle.spin)
    }
    selectedConnection.value = profiles.value[index].ssh_connection_id || ''
    if (selectedConnection.value) selectConnection()
    environmentNotice.value = '已导入并应用到当前环境。数据库、后台密码和 SSH 私钥需要在本机重新配置。'
  } catch (error) {
    profileError.value = error.message
  } finally {
    environmentImportBusy.value = false
  }
}

const templates = cachedRef('sql-templates', [])
const templateId = ref('')
const title = ref('')
const sqlText = ref('')
const names = ref([])
const sqlParameterOptions = ref({})
const parameters = ref({})
const sqlSearch = ref('')
const sqlDialog = ref(null)
const sqlParameterName = ref('')
const copiedSql = ref(false)
const filteredSqlTemplates = computed(() => templates.value.filter(item =>
  item.title.toLocaleLowerCase().includes(sqlSearch.value.trim().toLocaleLowerCase())))
const selectedSqlTemplate = computed(() => templates.value.find(item => item.template_id === templateId.value))
const registrationSqlTemplate = computed(() => templates.value.find(item => item.template_id === registrationSql.template_id))

async function selectRegistrationSqlTemplate() {
  const template = registrationSqlTemplate.value
  registrationSqlSpecs.value = []
  registrationSql.uid_parameter = ''
  registrationSql.parameters = {}
  registrationSqlError.value = ''
  if (!template) return
  registrationSqlBusy.value = true
  try {
    const result = await request('sql', { sql: template.sql })
    if (registrationSql.template_id !== template.template_id) return
    registrationSqlSpecs.value = result.parameters
    registrationSql.uid_parameter = result.parameters.find(item =>
      /^(uid|userid|user_id|bp_user)$/i.test(item.name))?.name ?? result.parameters[0]?.name ?? ''
    registrationSql.parameters = Object.fromEntries(result.parameters.map(item => [item.name, item.default]))
  } catch (error) {
    registrationSqlError.value = error.message
  } finally {
    registrationSqlBusy.value = false
  }
}
const sqlDatabaseConfigs = cachedRef('sql-database-configs', {})
const sqlDatabaseKey = computed(() => `${selectedProfile.value}:${currentProfile.value.name}`)
const sqlDatabaseConfig = computed(() => sqlDatabaseConfigs.value[sqlDatabaseKey.value])
const sqlDatabaseDialog = ref(null)
const sqlDatabaseDraft = reactive({ use_ssh: true, ssh_connection_id: '', host: '127.0.0.1', port: 3306, name: '', user: '', secret: '' })
const sqlDatabaseUrl = ref('')
const sqlImportedSsh = ref(null)
const sqlDatabaseError = ref('')
const sqlDatabaseNotice = ref('')
const sqlDatabaseBusy = ref(false)

function openSqlDatabaseDialog() {
  Object.assign(sqlDatabaseDraft, {
    use_ssh: true, ssh_connection_id: '', host: '127.0.0.1', port: 3306, name: '', user: '',
    ...(sqlDatabaseConfig.value || {}), secret: '',
  })
  if (sqlDatabaseDraft.use_ssh && !sqlDatabaseDraft.ssh_connection_id && sshConnections.value.length === 1) {
    sqlDatabaseDraft.ssh_connection_id = sshConnections.value[0].id
  }
  sqlDatabaseUrl.value = ''
  sqlImportedSsh.value = null
  sqlDatabaseError.value = ''
  sqlDatabaseNotice.value = ''
  sqlDatabaseDialog.value?.showModal()
}

function importSqlDatabaseUrl() {
  try {
    const { ssh, ...database } = parseMysqlConnectionUrl(sqlDatabaseUrl.value)
    sqlImportedSsh.value = null
    Object.assign(sqlDatabaseDraft, Object.fromEntries(Object.entries(database).filter(([, value]) => value !== '')))
    const guidance = []
    if (ssh) {
      const matching = sshConnections.value.find(item =>
        String(item.host || '').trim().toLowerCase() === ssh.host.trim().toLowerCase() &&
        String(item.user || '').trim() === ssh.user && Number(item.port || 22) === ssh.port &&
        (!ssh.auth_type || (item.auth_type || 'key') === ssh.auth_type))
      if (matching) {
        sqlDatabaseDraft.ssh_connection_id = matching.id
        sqlImportedSsh.value = null
      }
      else {
        sqlDatabaseDraft.ssh_connection_id = ''
        sqlImportedSsh.value = ssh
        guidance.push(`未找到 ${ssh.user}@${ssh.host}:${ssh.port} 的已保存 SSH 连接，可点击下方“新增 SSH 连接”，主机信息会自动填入。`)
      }
    } else {
      sqlDatabaseDraft.ssh_connection_id = ''
      guidance.push('已识别为数据库直连，无需配置 SSH 连接。')
    }
    if (!database.name && !sqlDatabaseDraft.name) guidance.push('这条 URI 没有数据库名，请填写下方“数据库名称”。')
    if (!database.secret && !sqlDatabaseConfig.value?.password_saved) guidance.push('这条 URI 没有数据库密码；如数据库需要密码，请在下方填写。')
    sqlDatabaseNotice.value = guidance.join(' ')
    sqlDatabaseUrl.value = ''
    sqlDatabaseError.value = ''
  } catch (error) {
    sqlImportedSsh.value = null
    sqlDatabaseNotice.value = ''
    sqlDatabaseError.value = error.message
  }
}

async function saveSqlDatabaseConfig() {
  if (sqlDatabaseDraft.use_ssh && !sshConnections.value.some(item => item.id === sqlDatabaseDraft.ssh_connection_id)) {
    sqlDatabaseError.value = '请选择已保存的 SSH 连接。'
    return
  }
  const { secret, ...configuration } = sqlDatabaseDraft
  if (!configuration.name.trim() || !configuration.user.trim() || !configuration.host.trim()) {
    sqlDatabaseError.value = '请填写数据库主机、库名和用户。'
    return
  }
  if (!secret && !sqlDatabaseConfig.value?.password_saved) {
    sqlDatabaseError.value = '请填写数据库密码。'
    return
  }
  sqlDatabaseBusy.value = true
  sqlDatabaseError.value = ''
  try {
    if (secret) await request('sql/database/credential', {
      environment: sqlDatabaseKey.value, action: 'save', secret,
    })
    sqlDatabaseConfigs.value = {
      ...sqlDatabaseConfigs.value,
      [sqlDatabaseKey.value]: { ...configuration, password_saved: Boolean(secret || sqlDatabaseConfig.value?.password_saved) },
    }
    sqlDatabaseDraft.secret = ''
    sqlDatabaseDialog.value?.close()
    results.sqlDb = null
  } catch (error) {
    sqlDatabaseError.value = error.message
  } finally {
    sqlDatabaseBusy.value = false
  }
}

function sqlDatabasePayload() {
  const config = sqlDatabaseConfig.value
  if (!config) throw new Error('请先为当前环境配置数据库连接。')
  const useSsh = config.use_ssh !== false
  const ssh = useSsh ? sshConnections.value.find(item => item.id === config.ssh_connection_id) : null
  if (useSsh && !ssh) throw new Error('请先为当前环境选择 SSH 连接。')
  return {
    environment: sqlDatabaseKey.value,
    use_ssh: useSsh, ...(useSsh ? { ssh } : {}),
    database: { host: config.host, port: config.port, name: config.name, user: config.user },
  }
}

function testSqlDatabase() {
  return run('sqlDb', () => request('sql/database/test', sqlDatabasePayload()))
}

function executeSqlTemplate() {
  if (!selectedSqlTemplate.value || busy.sqlExecute) return
  let connection
  try {
    connection = sqlDatabasePayload()
  } catch (error) {
    errors.sqlExecute = error.message
    return
  }
  if (!window.confirm(`在“${currentProfile.value.name}”数据库执行“${selectedSqlTemplate.value.title}”？脚本可能修改数据。`)) return
  return run('sqlExecute', () => request('sql/execute', {
    ...connection, sql: sqlText.value, parameters: parameters.value, confirmed: true,
  }))
}

function resetParameters() {
  names.value = []
  sqlParameterOptions.value = {}
  parameters.value = {}
  results.sql = null
  results.sqlExecute = null
  errors.sql = ''
  errors.sqlExecute = ''
}

function selectTemplate() {
  const item = templates.value.find(item => item.template_id === templateId.value)
  title.value = item?.title ?? ''
  sqlText.value = item?.sql ?? ''
  resetParameters()
  if (item) readParameters()
}

function openSqlDialog(create = false) {
  if (create) {
    templateId.value = ''
    title.value = ''
    sqlText.value = '@userid=xxx;\n'
    resetParameters()
  } else if (!selectedSqlTemplate.value) return
  sqlParameterName.value = ''
  sqlDialog.value?.showModal()
}

function addSqlParameter() {
  const name = sqlParameterName.value.trim()
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(name)) {
    errors.sql = '参数名只能包含字母、数字和下划线，且不能以数字开头。'
    return
  }
  if (new RegExp(`@${name}\\s*=`, 'i').test(sqlText.value)) {
    errors.sql = `@${name} 已存在。`
    return
  }
  sqlText.value = `@${name}=xxx;\n${sqlText.value}`
  sqlParameterName.value = ''
  errors.sql = ''
}

function saveTemplate() {
  return run('sql', async () => {
    if (!title.value.trim()) throw new Error('请输入模板名称')
    const { names } = await request('sql', { sql: sqlText.value })
    if (!names.length) throw new Error('请添加 SET @参数名=值; 或 @参数名=xxx; 声明')
    const id = templateId.value || newLocalId()
    if (templates.value.some(item => item.template_id !== id && item.title.toLowerCase() === title.value.trim().toLowerCase())) {
      throw new Error('已存在同名模板')
    }
    templates.value = templates.value.filter(item => item.template_id !== id)
    templates.value.push({ template_id: id, title: title.value.trim(), sql: sqlText.value })
    templateId.value = id
    sqlDialog.value?.close()
    await readParameters()
  })
}

function deleteSqlTemplate() {
  if (!selectedSqlTemplate.value || !window.confirm(`删除 SQL 模板“${selectedSqlTemplate.value.title}”？`)) return
  templates.value = templates.value.filter(item => item.template_id !== templateId.value)
  templateId.value = ''
  selectTemplate()
}

function importSqlFile(event) {
  const file = event.target.files[0]
  event.target.value = ''
  if (!file) return
  return run('sql', async () => {
    const sql = await file.text()
    const result = await request('sql', { sql })
    if (!result.names.length) throw new Error('SQL 中未找到可填写的 SET @参数名=值;')
    templateId.value = ''
    title.value = file.name.replace(/\.sql$/i, '')
    sqlText.value = sql
    resetParameters()
    sqlDialog.value?.showModal()
    return null
  })
}

function importTemplates(event) {
  const file = event.target.files[0]
  event.target.value = ''
  if (!file) return
  return run('sql', async () => {
    const { sql_templates: items } = readConfig(await file.text())
    if (!Array.isArray(items) || items.some(item => !item || !['template_id', 'title', 'sql'].every(
      key => typeof item[key] === 'string' && item[key].trim(),
    )) || new Set(items.map(item => item.template_id)).size !== items.length) {
      throw new Error('需要包含有效 sql_templates 数组的旧版 JSON')
    }
    const merged = new Map(templates.value.map(item => [item.template_id, item]))
    for (const { template_id, title, sql } of items) merged.set(template_id, { template_id, title, sql })
    templates.value = [...merged.values()]
    selectTemplate()
  })
}

function readParameters() {
  return run('sql', async () => {
    const result = await request('sql', { sql: sqlText.value })
    if (!result.names.length) throw new Error('未找到 SET @参数名=值; 或 @参数名=xxx; 声明')
    names.value = result.names
    sqlParameterOptions.value = Object.fromEntries(result.parameters.filter(item => item.options?.length).map(item => [item.name, item.options]))
    parameters.value = Object.fromEntries(result.parameters.map(item => [item.name, item.options?.length && !item.options.includes(item.default) ? '' : item.default]))
    return null
  })
}

function generateSql() {
  const environment = currentProfile.value.name
  return run('sql', async () => ({
    ...await request('sql', { sql: sqlText.value, parameters: parameters.value }),
    environment,
  }))
}

async function copyGeneratedSql() {
  try {
    await copyText(results.sql?.sql || '')
    copiedSql.value = true
    setTimeout(() => { copiedSql.value = false }, 2000)
  } catch {
    errors.sql = '复制失败，请检查浏览器剪贴板权限。'
  }
}

const tournamentSettings = reactive({ total: 1, parallel: 1, fund_amount: 100000, count_mode: 'fixed', spin_count: 30, spin_min: 10, spin_max: 30, spin_parallel: 1, bet_amount: 1000, email: '', verify_code: '' })
function validSpinRange(minimum, maximum) {
  return Number.isSafeInteger(minimum) && Number.isSafeInteger(maximum) &&
    minimum >= 1 && minimum <= maximum && maximum <= 500
}
function randomSpinCount(minimum, maximum) {
  return minimum + Math.floor(Math.random() * (maximum - minimum + 1))
}
const tournamentConfigs = cachedRef('tournament-configs', {})
const adminUser = reactive({ uid: '', action: 'query', wallet: 'money', status: 2, amount: '', remark: '' })
const adminUserActions = [
  { id: 'query', label: '查询用户' }, { id: 'orders', label: '查询订单' }, { id: 'kyc', label: '设置 KYC' },
  { id: 'add', label: '增加 SC' }, { id: 'deduct', label: '减少 SC' },
  { id: 'clear_both', label: '扣光两类 SC' },
]
const adminUserBusy = ref(false)
const adminUserError = ref('')
const adminUserResult = ref(null)

const adminOrderPage = ref(1)
const approvedOrderSerials = ref([])
const adminOrderNotice = ref('')
watch([() => adminUser.uid, () => adminUser.action, currentProfile], () => {
  adminUserResult.value = null
  adminUserError.value = ''
  adminOrderPage.value = 1
  approvedOrderSerials.value = []
  adminOrderNotice.value = ''
})

async function submitAdminUser(action = adminUser.action, orderSerial = '') {
  if (adminUserBusy.value || !tournamentConfig.value) return
  if (action === 'approve_order' && (!orderSerial ||
      !window.confirm(`确认通过 ${currentProfile.value.name} 环境中 UID ${adminUser.uid} 的订单 ${orderSerial}？`))) return
  if (!['query', 'orders', 'approve_order'].includes(action) &&
      !window.confirm(`确认在 ${currentProfile.value.name} 环境对 UID ${adminUser.uid} ${adminUserActions.find(item => item.id === adminUser.action)?.label}？`)) return
  adminUserBusy.value = true
  adminUserError.value = ''
  adminOrderNotice.value = ''
  if (action !== 'approve_order') adminUserResult.value = null
  try {
    const environment = tournamentKey.value
    const result = await request('test-account/admin', {
      ...adminUser, action, order_page: adminOrderPage.value, order_sn: orderSerial,
      api: currentProfile.value.api, environment,
      workflow: tournamentConfig.value, confirmed: true,
    })
    if (tournamentKey.value === environment) {
      if (action === 'approve_order') {
        approvedOrderSerials.value.push(orderSerial)
        adminOrderNotice.value = result.data.message
      } else {
        adminUserResult.value = result
      }
    }
  } catch (error) {
    adminUserError.value = error.message
  } finally {
    adminUserBusy.value = false
  }
}

const tournamentKey = computed(() => `${selectedProfile.value}:${currentProfile.value.name}`)
function adminOriginForApi(api) {
  return {
    [environmentValue("https://api.dev.example.com")]: environmentValue("https://admin.dev.example.com"),
    [environmentValue("https://hdapi.dev.example.com")]: environmentValue("https://hdadmin.dev.example.com"),
  }[api] || ''
}
const tournamentConfig = computed(() => {
  const saved = tournamentConfigs.value[tournamentKey.value]
  if (!saved) return null
  const admin = adminOriginForApi(currentProfile.value.api)
  if (!admin) return saved
  const updated = { ...saved }
  for (const field of ['fund_url', 'login_url', 'captcha_url']) {
    if (/^https:\/\/(?:hd)?admin\.awpdev\.top\//.test(updated[field] || '')) {
      updated[field] = updated[field].replace(/^https:\/\/(?:hd)?admin\.awpdev\.top/, admin)
    }
  }
  return updated
})
const tournamentDialog = ref(null)
const tournamentDialogMode = ref('full')
const tournamentDraft = reactive({ fund_url: '', login_url: '', captcha_url: '', admin_user: '', spin_url: '', spin_origin: '', game_url_path: '/v1/gamehall/self_game_url', game_id: '', bet_game_id: '', game_channel: '', game_type: 1, exit_event: '', cash_event: '', res_version: '', money_type: 'SC', fund_success_code: 0, admin_password: '' })
const tournamentConfigError = ref('')
const tournamentConfigBusy = ref(false)

function openTournamentConfig(mode = 'full') {
  tournamentDialogMode.value = mode === 'funding' ? 'funding' : 'full'
  const admin = adminOriginForApi(currentProfile.value.api)
  Object.assign(tournamentDraft, {
    fund_url: admin ? admin + '/api/operationManage/user/UpdateUserAccount' : '',
    login_url: admin ? admin + '/api/base/login' : '',
    captcha_url: admin ? admin + '/api/base/captcha' : '',
    admin_user: currentProfile.value.api === environmentValue("https://api.dev.example.com") ? 'admin' : '',
    spin_url: admin ? environmentValue("https://game.dev.example.com/v1/slot/spin") : '',
    spin_origin: admin ? currentProfile.value.web : '', game_url_path: '/v1/gamehall/self_game_url',
    game_id: admin ? 100001 : '', bet_game_id: admin ? 100001 : '', game_channel: admin ? 1 : '', game_type: 1,
    exit_event: admin ? environmentValue("https://res.dev.example.com/web/backtogame/web.html") : '',
    cash_event: admin ? environmentValue("https://res.dev.example.com/web/cashout/web.html") : '',
    res_version: admin ? 'b14d1' : '', money_type: 'SC',
    fund_success_code: 0, ...(tournamentConfig.value || {}), admin_password: '',
  })
  if (admin) {
    if (!tournamentDraft.spin_url) tournamentDraft.spin_url = environmentValue("https://game.dev.example.com/v1/slot/spin")
    if (!tournamentDraft.spin_origin) tournamentDraft.spin_origin = currentProfile.value.web
    if (!tournamentDraft.bet_game_id) tournamentDraft.bet_game_id = 100001
    if (!tournamentDraft.exit_event) tournamentDraft.exit_event = environmentValue("https://res.dev.example.com/web/backtogame/web.html")
    if (!tournamentDraft.cash_event) tournamentDraft.cash_event = environmentValue("https://res.dev.example.com/web/cashout/web.html")
  }
  tournamentConfigError.value = ''
  tournamentDialog.value?.showModal()
}

async function copyTournamentAccounts() {
  const rows = (tournamentBatch.value?.rows || []).filter(row => row.uid && row.email).sort((a, b) => a.number - b.number)
  if (!rows.length) return
  try {
    await copyText(rows.map(row => `${row.uid},${row.email}`).join('\n'))
    copiedTournament.value = true
    setTimeout(() => { copiedTournament.value = false }, 2000)
  } catch {
    errors.tournament = '复制失败，请检查浏览器剪贴板权限。'
  }
}

async function saveTournamentConfig() {
  const { admin_password, ...configuration } = tournamentDraft
  const fundingOnly = tournamentDialogMode.value === 'funding'
  let urlsValid = false
  try {
    const fund = new URL(configuration.fund_url)
    const login = new URL(configuration.login_url)
    const captcha = new URL(configuration.captcha_url)
    urlsValid = [fund, login, captcha].every(url => url.protocol === 'https:' && url.pathname !== '/') &&
      fund.origin === login.origin && login.origin === captcha.origin
    if (urlsValid && !fundingOnly) {
      const spin = new URL(configuration.spin_url)
      const origin = new URL(configuration.spin_origin)
      const exitEvent = new URL(configuration.exit_event)
      const cashEvent = new URL(configuration.cash_event)
      urlsValid = [spin, origin, exitEvent, cashEvent].every(url => url.protocol === 'https:') &&
        [spin, exitEvent, cashEvent].every(url => url.pathname !== '/') &&
        origin.href === origin.origin + '/'
    }
  } catch { /* The message below covers malformed URLs. */ }
  if (!urlsValid) {
    tournamentConfigError.value = fundingOnly
      ? '请填写有效的 HTTPS 后台登录、验证码和加钱地址。'
      : '请填写有效的 HTTPS 加钱、下注及游戏回调地址。'
    return
  }
  if (!configuration.admin_user.trim()) {
    tournamentConfigError.value = '请填写后台用户名。'
    return
  }
  if (!admin_password && !tournamentConfig.value?.password_saved) {
    tournamentConfigError.value = '请填写后台登录密码。'
    return
  }
  tournamentConfigBusy.value = true
  tournamentConfigError.value = ''
  try {
    if (admin_password) await request('tournament/credential', { environment: tournamentKey.value, action: 'save', secret: admin_password })
    tournamentConfigs.value = { ...tournamentConfigs.value,
      [tournamentKey.value]: { ...configuration, password_saved: Boolean(admin_password || tournamentConfig.value?.password_saved) } }
    tournamentDraft.admin_password = ''
    tournamentDialog.value?.close()
  } catch (error) {
    tournamentConfigError.value = error.message
  } finally {
    tournamentConfigBusy.value = false
  }
}

async function startTournament() {
  if (busy.tournament) return
  const { total, parallel, fund_amount, count_mode, spin_count, spin_min, spin_max, spin_parallel, bet_amount, email, verify_code } = tournamentSettings
  if (![total, parallel, fund_amount, spin_parallel, bet_amount].every(Number.isSafeInteger) ||
      total < 1 || total > 200 || parallel < 1 || parallel > 5 || fund_amount < 1 ||
      spin_parallel < 1 || spin_parallel > 5 || bet_amount < 1 ||
      !['fixed', 'random'].includes(count_mode) ||
      (count_mode === 'fixed' ? !validSpinRange(spin_count, spin_count) : !validSpinRange(spin_min, spin_max))) {
    errors.tournament = '请填写有效数量、金额（分）、1 到 5 路并发和 1 到 500 次的下注范围。'
    return
  }
  if (!tournamentConfig.value) {
    errors.tournament = '请先配置当前环境的加钱和下注接口。'
    return
  }
  if (currentProfile.value.mode === 'gray_ios' && (total !== 1 || !tournamentSettings.email || !tournamentSettings.verify_code)) {
    errors.tournament = '合规灰度注册需要邮箱验证码，每次只能创建 1 个账号。'
    return
  }
  const countDescription = count_mode === 'random' ? `每账号随机 ${spin_min}–${spin_max} 次` : `每账号 ${spin_count} 次`
  if (!window.confirm(`在“${currentProfile.value.name}”创建 ${total} 个账号，每个加钱 ${fund_amount} 分，${countDescription}下注、每次 ${bet_amount} 分（每账号 ${spin_parallel} 路并发）？\n加钱接口：${tournamentConfig.value.fund_url}\n下注接口：${tournamentConfig.value.spin_url}`)) return
  const profile = { ...currentProfile.value }
  const workflow = { ...tournamentConfig.value, auto_approve_funding: true }
  const environment = tournamentKey.value
  const task = reactive({ total, rows: [] })
  tournamentBatch.value = task
  let next = 0
  async function worker() {
    while (next < total) {
      const number = ++next
      const selectedCount = count_mode === 'random' ? randomSpinCount(spin_min, spin_max) : spin_count
      try {
        const row = await request('tournament/account', {
          ...profile, workflow, environment, fund_amount, spin_count: selectedCount, spin_parallel, bet_amount,
          email: email || '', verify_code: verify_code || '', confirmed: true,
        })
        task.rows.push({ number, ...row, spin_count: selectedCount })
      } catch (error) {
        task.rows.push({ number, spin_count: selectedCount, ok: false, stage: 'request', error: error.message })
      }
    }
  }
  await run('tournament', () => Promise.all(Array.from({ length: Math.min(total, parallel) }, worker)))
}

const existingSpin = reactive({ email: '', password: '', count_mode: 'fixed', spin_count: 10, spin_min: 5, spin_max: 10, bet_amount: 100, parallel: 1, fund_amount: 0 })
const existingSpinConfigs = cachedRef('existing-spin-configs', {})
const existingSpinWorkflow = reactive({ spin_url: '', game_url_path: '/v1/gamehall/self_game_url', game_id: '', bet_game_id: '', game_channel: '', game_type: 1, exit_event: '', cash_event: '', res_version: '', money_type: 'SC' })
const existingSpinResult = reactive({ logs: [], spins_done: 0, total: 0, uid: null, finished: false, ok: false })
const existingSpinCheckpoint = cachedRef('existing-spin-checkpoint', null)
const canResumeExistingSpin = computed(() => {
  const saved = existingSpinCheckpoint.value
  return saved && saved.environment === tournamentKey.value && saved.email === existingSpin.email &&
    saved.total === existingSpin.spin_count && saved.bet_amount === existingSpin.bet_amount &&
    saved.parallel === existingSpin.parallel && Array.isArray(saved.numbers) && saved.numbers.length < saved.total
})
const existingSpinLogEl = ref(null)

watch(tournamentKey, key => {
  const awp = Boolean(adminOriginForApi(currentProfile.value.api))
  const defaults = {
    spin_url: awp ? environmentValue("https://game.dev.example.com/v1/slot/spin") : '',
    game_url_path: '/v1/gamehall/self_game_url', game_id: awp ? 100001 : '',
    bet_game_id: awp ? 100001 : '', game_channel: awp ? 1 : '', game_type: 1,
    exit_event: awp ? environmentValue("https://res.dev.example.com/web/backtogame/web.html") : '',
    cash_event: awp ? environmentValue("https://res.dev.example.com/web/cashout/web.html") : '',
    res_version: awp ? 'b14d1' : '', money_type: 'SC',
  }
  const saved = existingSpinConfigs.value[key] || tournamentConfig.value || {}
  for (const field of Object.keys(defaults)) existingSpinWorkflow[field] = saved[field] || defaults[field]
  existingSpin.password = ''
  Object.assign(existingSpinResult, { logs: [], spins_done: 0, total: 0, uid: null, finished: false, ok: false })
  const savedRun = existingSpinCheckpoint.value
  if (savedRun?.environment === key && Array.isArray(savedRun.numbers) && savedRun.numbers.length < savedRun.total) {
    Object.assign(existingSpin, { email: savedRun.email, count_mode: 'fixed', spin_count: savedRun.total,
      bet_amount: savedRun.bet_amount, parallel: savedRun.parallel })
    Object.assign(existingSpinResult, { logs: [{ level: 'info', message: '上次还有未成功的下注。输入密码后可继续剩余次数。' }],
      spins_done: savedRun.numbers.length, total: savedRun.total, uid: savedRun.uid, finished: true, ok: false })
  }
}, { immediate: true })

async function startExistingSpin(resume = false) {
  if (busy.existingSpin) return
  if (resume && !canResumeExistingSpin.value) {
    errors.existingSpin = '继续下注的账号、次数、金额或并发数已变化，请恢复原设置或开始新任务。'
    return
  }
  const { email, password, count_mode, spin_count, spin_min, spin_max, bet_amount, parallel, fund_amount } = existingSpin
  if (!email || !password || ![bet_amount, parallel, fund_amount].every(Number.isSafeInteger) ||
      !['fixed', 'random'].includes(count_mode) ||
      (resume || count_mode === 'fixed' ? !validSpinRange(spin_count, spin_count) : !validSpinRange(spin_min, spin_max)) ||
      bet_amount < 1 || parallel < 1 || parallel > 5 || fund_amount < 0 || fund_amount > 100000000) {
    errors.existingSpin = '请填写邮箱、密码、1–500 次下注范围、正整数金额、0–1 亿分加钱金额和 1–5 路并发。'
    return
  }
  const savedRun = resume ? existingSpinCheckpoint.value : null
  const total = savedRun?.total ?? (count_mode === 'random' ? randomSpinCount(spin_min, spin_max) : spin_count)
  existingSpin.spin_count = total
  const successfulNumbers = new Set(savedRun?.numbers ?? [])
  const spinNumbers = Array.from({ length: total }, (_, index) => index + 1)
    .filter(number => !successfulNumbers.has(number))
  errors.existingSpin = ''
  if (resume) {
    existingSpinResult.logs.push({ level: 'info', message: `继续剩余 ${spinNumbers.length} 次下注。` })
    Object.assign(existingSpinResult, { spins_done: successfulNumbers.size, total, finished: false, ok: false })
  } else {
    existingSpinCheckpoint.value = null
    Object.assign(existingSpinResult, { logs: [], spins_done: 0, total, uid: null, finished: false, ok: false })
  }
  busy.existingSpin = true
  const workflow = { ...(tournamentConfig.value || {}), ...existingSpinWorkflow, auto_approve_funding: true }
  try {
    await streamRequest('tournament/spin-stream', {
      ...currentProfile.value, email, password, spin_count: spinNumbers.length,
      spin_numbers: spinNumbers, display_total: total, bet_amount, parallel, fund_amount,
      environment: tournamentKey.value, workflow, confirmed: true,
    }, event => {
      if (event.type === 'log') {
        const element = existingSpinLogEl.value
        const stayAtBottom = !element || element.scrollHeight - element.scrollTop - element.clientHeight < 48
        existingSpinResult.logs.push(event)
        if (event.level === 'success' && event.number) successfulNumbers.add(event.number)
        existingSpinResult.spins_done = successfulNumbers.size
        if (event.uid != null) existingSpinResult.uid = event.uid
        if (stayAtBottom) nextTick(() => { if (existingSpinLogEl.value) existingSpinLogEl.value.scrollTop = existingSpinLogEl.value.scrollHeight })
      } else if (event.type === 'done') {
        existingSpinResult.finished = true
        existingSpinResult.ok = event.ok && successfulNumbers.size === total
      }
    })
    if (!existingSpinResult.finished) throw new Error('连接已结束，但没有收到下注完成结果。')
    existingSpinConfigs.value = { ...existingSpinConfigs.value, [tournamentKey.value]: workflow }
  } catch (error) {
    errors.existingSpin = error.message
    existingSpinResult.finished = true
  } finally {
    existingSpinCheckpoint.value = existingSpinResult.ok ? null : {
      environment: tournamentKey.value, email, total, bet_amount, parallel,
      numbers: [...successfulNumbers].sort((a, b) => a - b), uid: existingSpinResult.uid,
    }
    existingSpin.password = ''
    existingSpin.fund_amount = 0
    busy.existingSpin = false
  }
}
</script>

<template>
  <div class="layout">
    <aside>
      <div class="brand"><span aria-hidden="true">›_</span><strong>本地测试工具</strong></div>
      <nav aria-label="工具">
        <div v-for="group in navigation" :key="group.label" class="nav-group">
          <div class="nav-label">{{ group.label }}</div>
          <button v-for="[item, icon] in group.items" :key="item" :aria-current="page === item ? 'page' : undefined"
            @click="page = item"><span aria-hidden="true">{{ icon }}</span>{{ item }}</button>
        </div>
      </nav>
    </aside>
    <main :class="{ 'registration-page': page === '测试账号与游客链接' }">
      <header class="page-header">
        <h1>{{ page }}</h1>
      <label v-if="['测试账号与游客链接', '用户后台操作', '锦标赛造数', '已有账号下注', '环境与参数', '主机工具', 'SQL 数据模板', '测试接口'].includes(page)" class="environment-picker">当前环境
          <select v-model="selectedProfile" :disabled="switchingDisabled">
            <option v-for="(profile, index) in profiles" :key="index" :value="index">{{ profile.name }}</option>
          </select>
        </label>
      </header>
      <template v-if="page === '测试账号与游客链接'">
        <section>
          <div class="panel-header"><h2>{{ currentProfile.mode === 'gray_ios' ? '账号注册' : '批量注册' }}</h2><code class="endpoint">{{ currentProfile.api }}/v1/user/register</code></div>
          <form class="registration-controls" @submit.prevent="registerBatch">
            <template v-if="currentProfile.mode === 'gray_ios'">
              <label>注册邮箱
                <input v-model.trim="grayRegistration.email" type="email" autocomplete="off" required :disabled="busy.register">
              </label>
              <label>邮箱验证码
                <input v-model.trim="grayRegistration.verify_code" autocomplete="off" required :disabled="busy.register">
              </label>
            </template>
            <div v-else class="registration-email-option">
              <label class="registration-sql-toggle"><input v-model="specifiedRegistrationEmail.enabled" type="checkbox" :disabled="busy.register">指定邮箱（只注册 1 个账号）</label>
              <label v-if="specifiedRegistrationEmail.enabled" class="registration-email-input">邮箱地址
                <input v-model.trim="specifiedRegistrationEmail.email" type="email" autocomplete="off" required :disabled="busy.register" placeholder="name@example.com">
              </label>
            </div>
            <label v-if="currentProfile.mode !== 'gray_ios' && !specifiedRegistrationEmail.enabled">注册总数量
              <input v-model.number="registration.total" type="number" min="1" step="1" required :disabled="busy.register">
            </label>
            <label v-if="currentProfile.mode !== 'gray_ios' && !specifiedRegistrationEmail.enabled">并发数
              <select v-model="registration.parallel" :disabled="busy.register">
                <option v-for="count in 5" :key="count" :value="count">{{ count === 1 ? '1（顺序注册）' : count }}</option>
              </select>
            </label>
            <label>注册平台
              <select v-model="registration.platform" :disabled="busy.register">
                <option value="android">Android</option>
                <option value="ios">iOS</option>
              </select>
            </label>
            <div class="registration-sql-options">
              <label class="registration-sql-toggle"><input v-model="registrationFunding.enabled" type="checkbox" :disabled="busy.register">注册成功后后台加钱</label>
              <div v-if="registrationFunding.enabled" class="registration-sql-database">
                <label>每个账号加钱金额（分）<input v-model.number="registrationFunding.amount" type="number" min="1" max="100000000" required :disabled="busy.register"></label>
                <span>{{ tournamentConfig ? `当前环境后台：${tournamentConfig.fund_url}` : '当前环境尚未配置后台加钱' }}</span>
                <button type="button" :disabled="busy.register" @click="openTournamentConfig('funding')">配置后台加钱</button>
              </div>
            </div>
            <div class="registration-sql-options">
              <label class="registration-sql-toggle"><input v-model="registrationSql.enabled" type="checkbox" :disabled="busy.register">注册成功后执行 SQL</label>
              <template v-if="registrationSql.enabled">
                <div class="registration-sql-fields">
                  <label>SQL 模板
                    <select v-model="registrationSql.template_id" :disabled="busy.register" @change="selectRegistrationSqlTemplate">
                      <option value="">请选择模板</option>
                      <option v-for="item in templates" :key="item.template_id" :value="item.template_id">{{ item.title }}</option>
                    </select>
                  </label>
                  <label v-if="registrationSqlSpecs.length">新账号 UID 写入参数
                    <select v-model="registrationSql.uid_parameter" :disabled="busy.register">
                      <option v-for="item in registrationSqlSpecs" :key="item.name" :value="item.name">{{ item.name }}</option>
                    </select>
                  </label>
                  <label v-for="item in registrationSqlSpecs.filter(item => item.name !== registrationSql.uid_parameter)" :key="item.name">{{ item.name }}
                    <input v-model="registrationSql.parameters[item.name]" :disabled="busy.register" required>
                  </label>
                </div>
                <div class="registration-sql-database">
                  <span>{{ sqlDatabaseConfig ? `当前环境数据库：${sqlDatabaseConfig.name}` : '当前环境尚未配置数据库' }}</span>
                  <button type="button" :disabled="busy.register" @click="openSqlDatabaseDialog">配置数据库</button>
                </div>
                <p v-if="registrationSqlError" role="alert">{{ registrationSqlError }}</p>
                <p class="field-hint">每个账号注册成功后，用该账号 UID 执行一次模板；SQL 失败可对该账号单独重试。</p>
              </template>
            </div>
            <button class="primary" :disabled="busy.register || registrationSqlBusy">{{ busy.register ? '注册中…' : '开始注册' }}</button>
          </form>
          <p v-if="errors.register" role="alert">{{ errors.register }}</p>
          <div v-if="batch">
            <div class="batch-progress">
              <div role="status">
                已处理 <strong>{{ batch.completed }} / {{ batch.total }}</strong>
                <span>注册成功 <strong>{{ batch.succeeded }}</strong></span>
                <span>未确认成功 <strong>{{ batch.completed - batch.succeeded }}</strong></span>
                <span v-if="batch.fundPlan">加钱成功 <strong>{{ batch.funded }} / {{ batch.succeeded }}</strong></span>
                <span v-if="batch.sqlPlan">SQL 成功 <strong>{{ batch.sqlSucceeded }} / {{ batch.succeeded }}</strong></span>
              </div>
              <progress :value="batch.completed" :max="batch.total" aria-label="批量注册进度"></progress>
            </div>
            <p v-if="batch.fundPlan" class="field-hint">后台加钱：{{ batch.fundPlan.environmentName }} · 每账号 {{ batch.fundPlan.amount }} 分</p>
            <p v-if="batch.sqlPlan" class="field-hint">SQL 模板：{{ batch.sqlPlan.title }} · 数据库：{{ batch.sqlPlan.environmentName }} / {{ batch.sqlPlan.connection.database.name }}</p>
            <p class="password-note">默认密码 <code>123456</code></p>
            <div class="actions">
              <button type="button" :disabled="!copyableAccounts.length" @click="copyAccounts(copyableAccounts, 'all')">
                {{ copiedAccount === 'all' ? '已复制全部账号' : `复制全部完成账号（${copyableAccounts.length}）` }}
              </button>
              <span class="copy-format">复制格式：uid,邮箱；每个账号一行</span>
            </div>
            <div class="registration-results">
              <table>
                <thead><tr><th scope="col">账号</th><th scope="col">用户 ID</th><th scope="col">adid</th><th scope="col">注册结果</th><th v-if="batch.fundPlan" scope="col">加钱结果</th><th v-if="batch.sqlPlan" scope="col">SQL 结果</th>
                  <th scope="col">advertising_id</th><th scope="col">复制</th></tr></thead>
                <tbody>
                  <tr v-for="row in batch.rows" :key="row.number">
                    <td><code>{{ row.email || '—' }}</code></td>
                    <td><code>{{ row.response?.data?.user?.id ?? '—' }}</code></td>
                    <td><code>{{ row.adid || '—' }}</code></td>
                    <td>
                      <span v-if="row.error" role="alert">{{ row.error }}</span>
                      <details v-else>
                        <summary :class="row.ok ? 'status-success' : 'status-failure'">
                          {{ row.ok ? '成功' : '未成功' }}（HTTP {{ row.status }}）
                        </summary>
                        <div v-if="row.response?.msg">{{ row.response.msg }}</div>
                        <textarea readonly rows="5" aria-label="解析后的注册响应"
                          :value="JSON.stringify(row.response, null, 2)"></textarea>
                      </details>
                    </td>
                    <td v-if="batch.fundPlan">
                      <span v-if="row.fund_status === 'running'">加钱中…</span>
                      <span v-else-if="row.fund_status === 'success'" class="status-success">成功：{{ batch.fundPlan.amount }} 分</span>
                      <span v-else-if="row.fund_status === 'pending'" role="status">{{ row.fund_error }}</span>
                      <template v-else-if="row.fund_status === 'error'">
                        <span role="alert">{{ row.fund_error }}</span>
                        <button type="button" :disabled="busy.register" @click="retryRegistrationFunding(row)">重试加钱</button>
                      </template>
                      <span v-else>未执行</span>
                    </td>
                    <td v-if="batch.sqlPlan">
                      <span v-if="row.sql_status === 'running'">执行中…</span>
                      <span v-else-if="row.sql_status === 'success'" class="status-success">成功：{{ row.sql_summary }}</span>
                      <span v-else-if="row.sql_status === 'waiting'">等待加钱成功</span>
                      <template v-else-if="row.sql_status === 'error'">
                        <span role="alert">{{ row.sql_error }}</span>
                        <button type="button" :disabled="busy.register" @click="retryRegistrationSql(row)">重试 SQL</button>
                      </template>
                      <span v-else>未执行</span>
                    </td>
                    <td><code>{{ row.advertising_id || '—' }}</code></td>
                    <td>
                      <button v-if="row.ok && row.response?.data?.user?.id != null && row.email && (!batch.fundPlan || row.fund_status === 'success') && (!batch.sqlPlan || row.sql_status === 'success')"
                        type="button" @click="copyAccounts([row], String(row.number))">
                        {{ copiedAccount === String(row.number) ? '已复制' : '复制账号' }}
                      </button>
                      <span v-else>—</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
        <section>
          <div class="panel-header"><h2>游客链接</h2><code class="endpoint">{{ currentProfile.web }}</code></div>
          <button class="primary" :disabled="busy.guest" @click="run('guest', () => request('test-account/guest', currentProfile))">
            生成游客链接
          </button>
          <p v-if="errors.guest" role="alert">{{ errors.guest }}</p>
          <template v-if="results.guest">
            <dl>
              <dt>advertising_id</dt><dd>{{ results.guest.advertising_id }}</dd>
              <dt>adid</dt><dd>{{ results.guest.adid }}</dd>
            </dl>
            <label>游客登录链接
              <textarea readonly rows="4" :value="results.guest.url" @focus="$event.target.select()"></textarea>
            </label>
            <a :href="results.guest.url" target="_blank" rel="noopener noreferrer">打开游客链接</a>
          </template>
        </section>
      </template>
      <section v-else-if="page === '锦标赛造数'" class="tournament-page">
        <div class="panel-header"><h2>注册账号并下注</h2><code class="endpoint">{{ currentProfile.api }}</code></div>
        <div class="sql-database-row"><span>{{ tournamentConfig ? '当前环境已配置加钱和下注接口' : '当前环境尚未配置造数接口' }}</span>
          <button type="button" @click="openTournamentConfig">配置接口</button></div>
        <form class="tournament-form" @submit.prevent="startTournament">
          <label v-if="currentProfile.mode === 'gray_ios'">注册邮箱<input v-model.trim="tournamentSettings.email" type="email" required></label>
          <label v-if="currentProfile.mode === 'gray_ios'">邮箱验证码<input v-model.trim="tournamentSettings.verify_code" required></label>
          <label>账号数量<input v-model.number="tournamentSettings.total" type="number" min="1" max="200" required></label>
          <label>账号并发数<select v-model.number="tournamentSettings.parallel"><option v-for="count in 5" :key="count" :value="count">{{ count }}</option></select></label>
          <label>每账号加钱（分）<input v-model.number="tournamentSettings.fund_amount" type="number" min="1" required></label>
          <label>下注次数模式<select v-model="tournamentSettings.count_mode"><option value="fixed">固定次数</option><option value="random">随机范围</option></select></label>
          <label v-if="tournamentSettings.count_mode === 'fixed'">每账号下注次数<input v-model.number="tournamentSettings.spin_count" type="number" min="1" max="500" required></label>
          <template v-else>
            <label>每账号最少下注次数<input v-model.number="tournamentSettings.spin_min" type="number" min="1" max="500" required></label>
            <label>每账号最多下注次数<input v-model.number="tournamentSettings.spin_max" type="number" min="1" max="500" required></label>
          </template>
          <label>每账号下注并发数<select v-model.number="tournamentSettings.spin_parallel"><option v-for="count in 5" :key="count" :value="count">{{ count }}</option></select></label>
          <label>每次下注金额（分）<input v-model.number="tournamentSettings.bet_amount" type="number" min="1" required></label>
          <div class="tournament-submit"><button class="primary" :disabled="busy.tournament || !tournamentConfig">{{ busy.tournament ? '造数中…' : '开始造数' }}</button></div>
        </form>
        <p class="field-hint">账号默认密码 123456；随机范围会给每个账号分别抽取一次下注次数。账号并发数控制同时造数的账号，每账号下注并发数控制同一账号同时下注的路数。</p>
        <p v-if="errors.tournament" role="alert">{{ errors.tournament }}</p>
        <div v-if="tournamentBatch" class="tournament-results">
          <div class="actions"><span>已完成 {{ tournamentBatch.rows.length }} / {{ tournamentBatch.total }} 个账号</span>
            <button type="button" :disabled="!tournamentBatch.rows.some(row => row.uid && row.email)" @click="copyTournamentAccounts">{{ copiedTournament ? '已复制' : '复制已注册账号（uid,邮箱）' }}</button></div>
          <div class="registration-results"><table><thead><tr><th>序号</th><th>UID</th><th>邮箱</th><th>阶段</th><th>已下注</th><th>结果</th></tr></thead>
            <tbody><tr v-for="row in [...tournamentBatch.rows].sort((a,b) => a.number-b.number)" :key="row.number">
              <td>{{ row.number }}</td><td>{{ row.uid ?? '—' }}</td><td>{{ row.email ?? '—' }}</td>
              <td>{{ { admin_login: '后台登录', register: '注册', fund: '加钱', login: '重新登录', game_entry: '进入游戏', spin: '下注', done: '完成', request: '请求' }[row.stage] || row.stage }}</td><td>{{ row.spins_done ?? 0 }} / {{ row.spin_count }}</td>
              <td :class="row.ok ? 'status-success' : 'status-failure'">{{ row.ok ? '完成' : row.error }}</td>
            </tr></tbody></table></div>
          <div class="tournament-log">
            <h3>运行日志</h3>
            <p v-if="!tournamentBatch.rows.length" class="field-hint">账号完成后会显示注册、加钱和每次下注的结果。</p>
            <div v-for="row in [...tournamentBatch.rows].sort((a,b) => a.number-b.number)" :key="row.number" class="tournament-log-account">
              <strong>账号 {{ row.number }} · {{ row.uid ?? '未注册' }} · {{ row.email ?? '—' }}</strong>
              <pre :class="row.ok ? 'status-success' : 'status-failure'">{{ (row.logs?.length ? row.logs : [row.error || '未返回日志']).join('\n') }}</pre>
            </div>
          </div>
        </div>
      </section>
      <section v-else-if="page === '已有账号下注'" class="tournament-page">
        <div class="panel-header"><h2>已有账号下注</h2><code class="endpoint">{{ currentProfile.api }}</code></div>
        <form class="tournament-form" @submit.prevent="startExistingSpin(false)">
          <label>邮箱<input v-model.trim="existingSpin.email" type="email" autocomplete="username" required></label>
          <label>密码<input v-model="existingSpin.password" type="password" autocomplete="current-password" required></label>
          <label>下注次数模式<select v-model="existingSpin.count_mode"><option value="fixed">固定次数</option><option value="random">随机范围</option></select></label>
          <label v-if="existingSpin.count_mode === 'fixed'">下注次数<input v-model.number="existingSpin.spin_count" type="number" min="1" max="500" required></label>
          <template v-else>
            <label>最少下注次数<input v-model.number="existingSpin.spin_min" type="number" min="1" max="500" required></label>
            <label>最多下注次数<input v-model.number="existingSpin.spin_max" type="number" min="1" max="500" required></label>
          </template>
          <label>每次下注金额（分）<input v-model.number="existingSpin.bet_amount" type="number" min="1" required></label>
          <label>并发数<select v-model.number="existingSpin.parallel"><option v-for="count in 5" :key="count" :value="count">{{ count }}</option></select></label>
          <label>下注前加钱（分，可选）<input v-model.number="existingSpin.fund_amount" type="number" min="0" max="100000000"></label>
          <div class="tournament-submit"><button class="primary" :disabled="busy.existingSpin">{{ busy.existingSpin ? '下注中…' : '开始下注' }}</button></div>
          <div v-if="canResumeExistingSpin" class="tournament-submit"><button type="button" :disabled="busy.existingSpin || !existingSpin.password" @click="startExistingSpin(true)">继续剩余 {{ existingSpinCheckpoint.total - existingSpinCheckpoint.numbers.length }} 次</button></div>
        </form>
        <p class="field-hint">SC 下注使用账号 money 余额。余额不足时会在下注前停止；如需先加钱，请填写金额并配置当前环境的后台连接。</p>
        <button type="button" :disabled="busy.existingSpin" @click="openTournamentConfig">配置后台加钱</button>
        <details class="sql-import-options"><summary>游戏接口设置</summary>
          <label>下注接口 URL<input v-model.trim="existingSpinWorkflow.spin_url" type="url" placeholder="https://game.example.com/v1/slot/spin"></label>
          <label>游戏入口路径<input v-model.trim="existingSpinWorkflow.game_url_path"></label>
          <div class="tournament-form">
            <label>游戏入口 ID<input v-model.number="existingSpinWorkflow.game_id" type="number" min="1"></label>
            <label>下注游戏 ID<input v-model.number="existingSpinWorkflow.bet_game_id" type="number" min="1"></label>
            <label>游戏渠道<input v-model.number="existingSpinWorkflow.game_channel" type="number" min="1"></label>
            <label>游戏入口 type<input v-model.number="existingSpinWorkflow.game_type" type="number" min="1"></label>
            <label>币种<input v-model.trim="existingSpinWorkflow.money_type"></label>
            <label>资源版本<input v-model.trim="existingSpinWorkflow.res_version"></label>
          </div>
          <label>退出回调地址<input v-model.trim="existingSpinWorkflow.exit_event" type="url"></label>
          <label>收银回调地址<input v-model.trim="existingSpinWorkflow.cash_event" type="url"></label>
        </details>
        <p class="field-hint">Dev 测试和灰度环境都可使用。每轮只登录一次；单笔下注失败会记录日志并继续其他次数。结束后重新输入密码，可重试未成功的下注序号。遇到请求频率限制时，请稍后再继续。</p>
        <p v-if="errors.existingSpin" role="alert">{{ errors.existingSpin }}</p>
        <div class="batch-progress" v-if="existingSpinResult.total">
          <div><span>已下注 <strong>{{ existingSpinResult.spins_done }} / {{ existingSpinResult.total }}</strong></span>
            <span v-if="existingSpinResult.uid">UID {{ existingSpinResult.uid }}</span>
            <span v-if="existingSpinResult.finished" :class="existingSpinResult.ok ? 'status-success' : 'status-failure'">{{ existingSpinResult.ok ? '全部完成' : existingSpinResult.logs.some(entry => entry.failed_number) ? '部分失败，可重试' : '已停止' }}</span></div>
          <progress :value="existingSpinResult.spins_done" :max="existingSpinResult.total"></progress>
        </div>
        <div v-if="existingSpinResult.total" ref="existingSpinLogEl" class="tournament-log existing-spin-log" aria-live="polite" aria-label="实时下注日志">
          <p v-if="!existingSpinResult.logs.length" class="field-hint">正在连接，等待第一条日志…</p>
          <div v-for="(entry, index) in existingSpinResult.logs" :key="index" :class="entry.level === 'error' ? 'status-failure' : entry.level === 'success' ? 'status-success' : ''">{{ entry.message }}</div>
        </div>
      </section>
      <section v-else-if="page === 'Base64 工具'">
        <label>输入内容<textarea v-model="base64Input" rows="6" spellcheck="false"></textarea></label>
        <div class="actions">
          <button type="button" class="primary" :disabled="!base64Input" @click="convertBase64(false)">编码</button>
          <button type="button" :disabled="!base64Input" @click="convertBase64(true)">解码</button>
        </div>
        <p v-if="base64Error" role="alert">{{ base64Error }}</p>
        <template v-if="base64Result !== null">
          <label>转换结果<textarea :value="base64Result" rows="6" readonly></textarea></label>
          <button type="button" @click="copyLinkValue(base64Result, '转换结果')">复制结果</button>
          <p v-if="linkCopyStatus" role="status">{{ linkCopyStatus }}</p>
        </template>
      </section>
      <section v-else-if="page === '接口响应解析'" class="response-parser">
        <div class="panel-header"><h2>解析接口响应</h2><span class="field-hint">粘贴后自动解析，仅在当前页面处理</span></div>
        <label>响应 JSON
          <textarea v-model="responseInput" rows="9" spellcheck="false" placeholder='{"code":1,"data":"...","msg":"..."}' @input="responseCopyStatus = ''"></textarea>
        </label>
        <p v-if="responseParse.error" role="alert">{{ responseParse.error }}</p>
        <template v-if="responseParse.value">
          <div class="response-summary">
            <div><span>code</span><strong>{{ responseParse.value.decoded.code ?? '—' }}</strong></div>
            <div><span>msg</span><strong>{{ responseParse.value.decoded.msg ?? '—' }}</strong></div>
          </div>
          <p v-if="responseParse.value.fields.length" class="field-hint">已解码：{{ responseParse.value.fields.join('、') }}</p>
          <p v-else class="field-hint">data 和 msg 未检测到可解码的 Base64，原值已保留。</p>
          <div class="panel-header quick-links-header"><h2>解析结果</h2>
            <button type="button" @click="copyParsedResponse">复制结果 JSON</button>
          </div>
          <p v-if="responseCopyStatus" role="status">{{ responseCopyStatus }}</p>
          <pre aria-label="解析后的接口响应">{{ JSON.stringify(responseParse.value.decoded, null, 2) }}</pre>
        </template>
      </section>
      <section v-else-if="page === '时间戳工具' || page === '主机工具'">
        <template v-if="page === '时间戳工具'">
          <form @submit.prevent="run('time', () => request('timestamp', timestamp))">
            <label>Unix 秒、毫秒或日期时间
              <input v-model="timestamp.value" placeholder="留空使用当前时间">
            </label>
            <label>偏移小时<input v-model="timestamp.hours" type="number" step="1"></label>
            <button :disabled="busy.time">转换</button>
          </form>
          <p v-if="errors.time" role="alert">{{ errors.time }}</p>
        </template>
        <template v-else>
          <div class="panel-header">
            <h2>SSH 连接</h2>
            <button type="button" @click="openConnectionDialog(true)">新增连接</button>
            <button type="button" :disabled="!selectedConnection" @click="openConnectionDialog()">编辑连接</button>
          </div>
          <label>已保存的连接
            <select v-model="selectedConnection" :disabled="busy.host" @change="selectConnection(true)">
              <option value="">请选择连接</option>
              <option v-for="item in sshConnections" :key="item.id" :value="item.id">{{ item.name }} · {{ item.user }}@{{ item.host }}</option>
            </select>
          </label>
          <nav class="host-tabs" aria-label="主机工具分类">
            <button v-for="tab in hostTabs" :key="tab.id" type="button" :aria-pressed="hostTab === tab.id"
              @click="hostTab = tab.id">{{ tab.label }}</button>
          </nav>
          <HostCommands v-show="hostTab !== 'time'" :host="host" :section="hostTab" />
          <form v-show="hostTab === 'time'" class="host-time-form" @submit.prevent="changeHostTime()">
            <div class="actions">
              <button type="button" :disabled="busy.host || !host.host || !host.user"
                @click="readHostTime">测试连接并读取时间</button>
            </div>
            <div class="offset-builder">
              <div class="offset-fields">
                <label>基准秒时间戳
                  <input v-model="hostBaseSeconds" inputmode="numeric" placeholder="先获取当前时间或读取服务器时间">
                </label>
                <label>偏移小时
                  <input v-model="hostOffsetHours" type="number" step="any" placeholder="正数向后，负数向前">
                </label>
              </div>
              <div class="actions">
                <button type="button" @click="fillCurrentTime">获取当前时间</button>
                <button v-if="results.host" type="button" @click="useServerTime">使用服务器时间</button>
                <button type="button" @click="generateOffsetTime">生成目标秒数</button>
              </div>
              <p class="field-hint">当前时间取自本机时钟；偏移 1 小时等于 3600 秒。</p>
            </div>
            <label>目标秒时间戳（也可输入日期时间）
              <input v-model="host.set_time" inputmode="numeric" placeholder="例如 1794825281">
            </label>
            <div v-if="targetClockRows.length" class="clock-preview">
              <span>目标时间预览</span>
              <span v-for="row in targetClockRows" :key="row.label"><b>{{ row.label }}</b> {{ row.value }}</span>
            </div>
            <div class="actions">
              <button type="submit" :disabled="busy.host || !host.host || !host.user || !host.set_time">修改为目标时间</button>
              <button type="button" :disabled="busy.host || !host.host || !host.user"
                @click="changeHostTime(true)">同步为本机当前时间</button>
            </div>
          </form>
          <p v-if="hostTab === 'time' && errors.host" role="alert">{{ errors.host }}</p>
        </template>
        <div v-if="page === '主机工具' && hostTab === 'time' && results.host" class="host-clock">
          <div class="host-clock-main">
            <div><span>当前服务器秒时间戳</span><strong>{{ results.host.epoch_seconds }}</strong></div>
            <div class="actions">
              <button type="button" @click="copyTimeValue(results.host.epoch_seconds, 'seconds')">{{ copiedHostValue === 'seconds' ? '已复制' : '复制秒数' }}</button>
              <button type="button" @click="useServerTime">填入目标</button>
            </div>
          </div>
          <div class="clock-zones">
            <div v-for="row in serverClockRows" :key="row.label">
              <span>{{ row.label }}</span><code>{{ row.value }}</code>
              <button type="button" @click="copyTimeValue(row.value, row.label)">{{ copiedHostValue === row.label ? '已复制' : '复制' }}</button>
            </div>
          </div>
        </div>
        <dl v-if="page === '时间戳工具' && results.time" class="timestamp-results">
          <template v-for="(label, key) in timeLabels" :key="key">
            <dt>{{ label }}</dt>
            <dd>
              <code>{{ results.time[key] }}</code>
              <button type="button" :aria-label="`${copiedHostValue === 'time:' + key ? '已复制' : '复制'} ${label}`"
                @click="copyTimeValue(results.time[key], 'time:' + key, 'time')">{{ copiedHostValue === 'time:' + key ? '已复制' : '复制' }}</button>
            </dd>
          </template>
        </dl>
      </section>
      <section v-else-if="page === 'SSH 私钥'">
        <div class="panel-header"><h2>SSH 私钥库</h2><span class="field-hint">导入一次，可供多个 SSH 连接使用</span></div>
        <label>名称（可选）<input v-model.trim="sshKeyName" placeholder="例如 测试服务器通用私钥"></label>
        <label>导入私钥文件<input type="file" :disabled="sshKeyBusy" @change="importSharedKey"></label>
        <p class="field-hint">私钥只保存在本机工具的私钥目录；连接密码或私钥口令仍保存在 Windows 凭据管理器中。</p>
        <p v-if="sshKeyError" role="alert">{{ sshKeyError }}</p>
        <p v-if="sshKeyMessage" class="status-success">{{ sshKeyMessage }}</p>
        <h3>已导入私钥（{{ sshKeys.length }}）</h3>
        <p v-if="!sshKeys.length" class="field-hint">尚未导入私钥。以前已导入的文件会自动出现在这里。</p>
        <ul v-else class="ssh-key-list">
          <li v-for="key in sshKeys" :key="key.id">
            <div><strong>{{ key.name }}</strong><code>{{ key.path }}</code>
              <small>{{ sshConnections.filter(connection => connection.key_path === key.path).length }} 个连接使用</small></div>
            <button type="button" :disabled="sshKeyBusy" @click="deleteSharedKey(key)">删除</button>
          </li>
        </ul>
      </section>
      <template v-else-if="page === 'Android 安装' || page === 'Android 日志' || page === 'iOS 安装'"></template>
      <section v-else-if="page === '用户后台操作'">
        <div class="panel-header"><h2>用户后台操作</h2>
          <button type="button" @click="openTournamentConfig('funding')">配置后台</button>
        </div>
        <form @submit.prevent="submitAdminUser()">
          <label>用户 UID<input v-model.trim="adminUser.uid" inputmode="numeric" pattern="[0-9]+" required :disabled="adminUserBusy"></label>
          <label>操作<select v-model="adminUser.action" :disabled="adminUserBusy">
            <option v-for="item in adminUserActions" :key="item.id" :value="item.id">{{ item.label }}</option>
          </select></label>
          <template v-if="adminUser.action === 'kyc'">
            <label>KYC 状态<select v-model="adminUser.status">
              <option :value="2">失败</option><option :value="3">成功</option>
            </select></label>
          </template>
          <template v-if="['add', 'deduct'].includes(adminUser.action)">
            <label>余额类型<select v-model="adminUser.wallet">
              <option value="money">可撤出 SC</option><option value="bonus">不可撤出 SC</option>
            </select></label>
            <label>金额（分）<input v-model.number="adminUser.amount" type="number" min="1" max="100000000" step="1" required></label>
            <label>备注<input v-model="adminUser.remark"></label>
          </template>
          <label v-if="adminUser.action === 'orders'">页码
            <input v-model.number="adminOrderPage" type="number" min="1" max="100000" required :disabled="adminUserBusy" @input="adminUserResult = null; adminOrderNotice = ''">
          </label>
          <button :disabled="adminUserBusy || !tournamentConfig">{{ adminUserBusy ? '处理中…' : adminUser.action === 'orders' ? '查询订单' : '提交' }}</button>
        </form>
        <p v-if="adminUserError" role="alert">{{ adminUserError }}</p>
        <div v-if="adminUserResult?.orders">
          <div v-if="adminUserResult.orders.length" class="admin-order-table">
            <table>
              <thead><tr><th>订单号</th><th>创建时间（UTC）</th><th>订单金额</th><th>操作</th></tr></thead>
              <tbody>
                <tr v-for="order in adminUserResult.orders" :key="order.serial">
                  <td>{{ order.serial }}</td><td>{{ order.created_at || '—' }}</td><td>{{ order.amount ?? '—' }}</td>
                  <td><button type="button" :disabled="adminUserBusy || approvedOrderSerials.includes(order.serial)"
                    @click="submitAdminUser('approve_order', order.serial)">
                    {{ approvedOrderSerials.includes(order.serial) ? '已通过' : '通过' }}
                  </button></td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-else>本页没有订单。</p>
          <p v-if="adminOrderNotice" role="status">{{ adminOrderNotice }}</p>
        </div>
        <p v-else-if="adminUserResult?.pending" role="status">{{ adminUserResult.pending }}</p>
        <p v-else-if="adminUserResult?.approved" role="status">已通过审核。</p>
        <p v-else-if="adminUserResult?.data?.message" role="status">{{ adminUserResult.data.message }}</p>
        <pre v-else-if="adminUserResult">{{ JSON.stringify(adminUserResult.data ?? adminUserResult, null, 2) }}</pre>
      </section>
      <section v-else-if="isTestApi" class="test-api-panel">
        <div class="panel-header quick-links-header">
          <h2>接口模板</h2>
          <div class="actions">
            <button type="button" class="primary" @click="openLinkDialog()">新增接口</button>
            <button type="button" :disabled="!selectedApi" @click="openLinkDialog(selectedApi)">编辑</button>
            <button type="button" :disabled="!selectedApi"
              @click="links = links.filter(item => item.id !== selectedApiId); selectedApiId = ''">删除</button>
          </div>
        </div>
        <label>搜索接口<input v-model="search" type="search" placeholder="名称、路径或参数名"></label>
        <label>选择模板
          <select v-model="selectedApiId" >
            <option value="" disabled>选择接口模板</option>
            <option v-for="item in visibleLinks" :key="item.id" :value="item.id">{{ item.method || 'GET' }} · {{ item.title }} · {{ item.url }}</option>
          </select>
        </label>
        <p v-if="!visibleLinks.length" class="field-hint">没有匹配的接口模板。</p>
        <template v-if="selectedApi">
          <h3 v-if="selectedApi.fields.some(field => field.runtime !== false)">运行时参数</h3>
          <div class="api-form-grid">
            <label v-for="field in selectedApi.fields.filter(field => field.runtime !== false)" :key="field.key">{{ field.key }}
            <input v-model="apiParameters[field.key]" spellcheck="false" required>
          </label>
          </div>
          <div class="api-request-preview">
            <span>{{ apiMethod }} 请求地址</span>
            <p>{{ apiRequestUrl || '填写运行时参数后生成' }}</p>
          </div>
          <label v-if="apiMethod === 'POST'">JSON 请求体<textarea :value="apiRequestBody" rows="4" readonly></textarea></label>
          <div class="actions">
            <button type="button" class="primary" :disabled="!apiRequestUrl || apiSending" @click="sendApiRequest">{{ apiSending ? '发送中…' : '发送请求' }}</button>
            <button type="button" :disabled="!apiRequestUrl" @click="copyLinkValue(apiRequestUrl, '接口地址')">复制地址</button>
            <button v-if="apiMethod === 'POST'" type="button" :disabled="!apiRequestBody"
              @click="copyLinkValue(apiRequestBody, 'JSON 请求体')">复制请求体</button>
            <a v-else-if="apiRequestUrl" :href="apiRequestUrl" target="_blank" rel="noopener noreferrer">打开 GET 接口</a>
          </div>
          <p v-if="linkCopyStatus" role="status">{{ linkCopyStatus }}</p>
          <p v-if="apiSendError" role="alert">{{ apiSendError }}</p>
          <section v-if="apiResponse" class="api-response">
            <div class="actions"><strong>响应 · HTTP {{ apiResponse.status }}</strong>
              <button type="button" :disabled="!formattedApiResponse" @click="copyLinkValue(formattedApiResponse, '响应')">复制响应</button>
            </div>
            <pre>{{ formattedApiResponse || '响应体为空' }}</pre>
            <p v-if="apiResponse.truncated" class="field-hint">已显示响应前 256 KB。</p>
          </section>
        </template>
      </section>
      <section v-else-if="page === '快捷访问'">
        <div class="panel-header quick-links-header">
          <h2>已保存链接（{{ links.length }}）</h2>
          <div class="actions">
            <button type="button" class="primary" @click="openLinkDialog()">添加链接</button>
            <button type="button" :disabled="busy.links" @click="linkImportInput.click()">导入链接</button>
            <button type="button" :disabled="!links.length" @click="exportLinks">导出链接</button>
            <input ref="linkImportInput" type="file" accept=".json,application/json" hidden @change="importLinks">
          </div>
        </div>
        <p v-if="errors.links" role="alert">{{ errors.links }}</p>
        <label>查找链接或字段名<input v-model="search" type="search"></label>
        <p v-if="linkCopyStatus" role="status">{{ linkCopyStatus }}</p>
        <p v-if="!visibleLinks.length">{{ links.length ? '没有匹配的链接。' : '添加链接或导入旧版 quick_access.json。' }}</p>
        <ul v-else class="quick-links">
          <li v-for="item in visibleLinks" :key="item.id">
            <div>
              <a :href="item.url" target="_blank" rel="noopener noreferrer">{{ item.title }}</a>
              <span v-if="item.category"> · {{ item.category }}</span>
              <div class="endpoint">{{ item.url }}</div>
              <div v-if="item.fields?.length" class="actions quick-link-fields">
                <button v-for="field in item.fields" :key="field.key" type="button"
                  @click="copyLinkValue(field.value, field.key)">复制{{ field.key }}</button>
              </div>
            </div>
            <button type="button" @click="copyLinkValue(item.url, '网址')">复制网址</button>
            <button type="button" @click="openLinkDialog(item)">编辑</button>
            <button type="button" @click="item.pinned = !item.pinned">{{ item.pinned ? '取消置顶' : '置顶' }}</button>
            <button type="button" @click="links = links.filter(link => link.id !== item.id)">删除</button>
          </li>
        </ul>
      </section>
      <section v-else-if="page === '环境与参数'">
        <h2>当前环境</h2>
        <p class="field-hint">保存后，注册、游客链接、后台加钱、下注、SQL 和主机工具会读取当前环境的配置。</p>
        <form @submit.prevent="saveProfile">
          <label>链接类型
            <select v-model="profileDraft.mode">
              <option value="dev">Dev 游客</option>
              <option value="gray_ios">灰度 iOS 合规</option>
              <option value="gray_noncompliant">灰度（非合规）</option>
              <option value="production">正式服</option>
            </select>
          </label>
          <label v-for="(label, field) in profileFields" :key="field">
            {{ label }}
            <input v-model.trim="profileDraft[field]" :type="['web', 'api'].includes(field) ? 'url' : 'text'"
              required>
          </label>
          <label>当前环境的 SSH 连接
            <select v-model="profileDraft.ssh_connection_id">
              <option value="">未配置</option>
              <option v-for="item in sshConnections" :key="item.id" :value="item.id">{{ item.name }} · {{ item.user }}@{{ item.host }}</option>
            </select>
          </label>
          <div class="actions">
            <button type="button" @click="openConnectionDialog(true, 'environment')">新增 SSH 连接</button>
            <button type="button" :disabled="!profileDraft.ssh_connection_id" @click="openConnectionDialog(false, 'environment')">编辑 SSH 连接</button>
          </div>
          <div class="actions">
            <button :disabled="switchingDisabled">{{ editingProfile < 0 ? '保存新环境' : '保存当前环境' }}</button>
            <button type="button" @click="editProfile(editingProfile < 0 ? selectedProfile : -1)">
              {{ editingProfile < 0 ? '取消新增' : '新增环境' }}
            </button>
          </div>
        </form>
        <p v-if="profileError" role="alert">{{ profileError }}</p>
        <div class="environment-integrations">
          <div><strong>数据库与 SQL</strong><span>{{ sqlDatabaseConfig ? `${sqlDatabaseConfig.name} · ${sqlDatabaseConfig.use_ssh === false ? '直连' : 'SSH 隧道'}${sqlDatabaseConfig.password_saved ? '' : ' · 待设置密码'}` : '未配置数据库连接' }}</span>
            <button type="button" @click="openSqlDatabaseDialog">配置数据库</button>
            <button type="button" @click="page = 'SQL 数据模板'">打开 SQL 模板</button></div>
          <div><strong>后台加钱与锦标赛</strong><span>{{ tournamentConfig ? `${tournamentConfig.fund_url}${tournamentConfig.password_saved ? '' : ' · 待设置后台密码'}` : '未配置后台接口' }}</span>
            <button type="button" @click="openTournamentConfig('funding')">配置后台加钱</button>
            <button type="button" @click="openTournamentConfig">配置锦标赛</button></div>
          <div><strong>已有账号下注</strong><span>{{ existingSpinConfigs[tournamentKey]?.spin_url || tournamentConfig?.spin_url || '未配置下注接口' }}</span>
            <button type="button" @click="page = '已有账号下注'">打开下注</button></div>
          <div><strong>主机时间</strong><span>{{ currentProfile.ssh_connection_id ? `${host.user}@${host.host}:${host.port}` : '当前环境未选择 SSH 连接' }}</span>
            <button type="button" @click="page = '主机工具'">打开主机工具</button></div>
        </div>
        <h2>环境配置备份</h2>
        <p class="field-hint">导出当前环境及关联的数据库、后台、下注和 SSH 连接设置。密码与私钥文件不写入备份。</p>
        <div class="actions">
          <button type="button" @click="exportEnvironment">导出当前环境</button>
          <button type="button" :disabled="distributionBusy" @click="packageDistribution">{{ distributionBusy ? '正在打包缓存…' : '生成内部直用 Windows 分发包' }}</button>
          <label class="environment-import">导入到当前环境<input type="file" accept=".json,application/json" :disabled="environmentImportBusy" @change="importEnvironment"></label>
        </div>
        <p class="field-hint">内部直用包包含 SQL 模板、SSH 指令集、APK/IPA、环境与 SSH 连接，以及连接用到的私钥和已保存的口令。解压后启动即可导入。</p>
        <p v-if="distributionNotice" role="status">{{ distributionNotice }}</p>
        <p v-if="distributionError" role="alert">{{ distributionError }}</p>
        <p v-if="environmentNotice" class="status-success">{{ environmentNotice }}</p>
      </section>
      <section v-else-if="page === '账号分层'">
        <form @submit.prevent="run('player', () => request('player', player))">
          <label v-for="(label, key) in { charge: '累计充值', withdraw: '累计提现', money: '余额', bonus: '赠金' }" :key="key">
            {{ label }}（分）<input v-model="player[key]" type="number" min="0" step="1" required>
          </label>
          <label>目标分层
            <select v-model="player.target">
              <option value="">按当前金额计算</option>
              <option v-for="(label, key) in targets" :key="key" :value="key">{{ label }}</option>
            </select>
          </label>
          <template v-if="player.target">
            <label>渠道<select v-model="player.channel"><option value="general">通用</option><option value="fb">FB</option></select></label>
            <label>VIP<select v-model="player.vip"><option v-for="vip in [4, 5, 6]" :key="vip" :value="vip">VIP{{ vip }}</option></select></label>
          </template>
          <button :disabled="busy.player">计算预览</button>
        </form>
        <p v-if="errors.player" role="alert">{{ errors.player }}</p>
        <dl v-if="results.player">
          <dt>公式分层</dt><dd>{{ results.player.tier_label }}</dd>
          <dt>净利润（分）</dt><dd>{{ results.player.net_profit }}</dd>
          <dt>利润率</dt><dd>{{ results.player.profit_rate === null ? '—' : (results.player.profit_rate * 100).toFixed(2) + '%' }}</dd>
          <dt>累计充值（分）</dt><dd>{{ results.player.charge_total }}</dd>
          <dt>累计提现（分）</dt><dd>{{ results.player.withdraw_total }}</dd>
          <dt>当前余额（分）</dt><dd>{{ results.player.balance }}</dd>
          <template v-if="results.player.vip_level"><dt>目标 VIP</dt><dd>{{ results.player.vip_level }}</dd></template>
        </dl>
      </section>
      <section v-else-if="page === 'SQL 数据模板'" class="sql-workspace">
        <div class="sql-columns">
          <div class="sql-list-panel">
            <h2>选择模板</h2>
            <input v-model="sqlSearch" aria-label="搜索 SQL 模板" placeholder="输入标题检索…">
            <div class="sql-template-list" role="listbox" aria-label="SQL 模板">
              <button v-for="item in filteredSqlTemplates" :key="item.template_id" type="button" role="option"
                :aria-selected="templateId === item.template_id" :class="{ selected: templateId === item.template_id }"
                @click="templateId = item.template_id; selectTemplate()" @dblclick="openSqlDialog()">{{ item.title }}</button>
              <p v-if="!filteredSqlTemplates.length">{{ templates.length ? '没有匹配的模板' : '暂无模板，可新增或导入' }}</p>
            </div>
            <div class="actions sql-list-actions">
              <button @click="openSqlDialog(true)">新增 SQL</button>
              <button :disabled="!selectedSqlTemplate" @click="openSqlDialog()">编辑</button>
              <button :disabled="!selectedSqlTemplate" @click="deleteSqlTemplate">删除</button>
              <button :disabled="!templates.length" @click="download('sql_templates.json', JSON.stringify({ sql_templates: templates }, null, 2))">导出</button>
            </div>
            <details class="sql-import-options"><summary>导入 SQL 或模板集合</summary>
              <label>单个 SQL 文件<input type="file" accept=".sql,text/plain" :disabled="busy.sql" @change="importSqlFile"></label>
              <label>模板集合 JSON<input type="file" accept=".json,application/json" :disabled="busy.sql" @change="importTemplates"></label>
            </details>
          </div>
          <div class="sql-generate-panel">
            <h2>生成与执行</h2>
            <div class="sql-selected"><small>已选模板</small><strong>{{ selectedSqlTemplate?.title || '未选择' }}</strong></div>
            <div class="sql-database-row">
              <span>{{ sqlDatabaseConfig ? `数据库：${sqlDatabaseConfig.name} · ${sqlDatabaseConfig.use_ssh === false ? '直连' : 'SSH 隧道'}` : '当前环境未配置数据库' }}</span>
              <button type="button" @click="openSqlDatabaseDialog">配置数据库</button>
              <button type="button" :disabled="!sqlDatabaseConfig || busy.sqlDb" @click="testSqlDatabase">{{ busy.sqlDb ? '连接中…' : '测试连接' }}</button>
            </div>
            <p v-if="results.sqlDb?.connected" class="status-success">已连接 {{ results.sqlDb.db_name }} · {{ results.sqlDb.server_version }}</p>
            <p v-if="errors.sqlDb" role="alert">{{ errors.sqlDb }}</p>
            <p class="field-hint">选择模板后自动识别参数。执行前会再次确认环境。</p>
            <form v-if="names.length" class="sql-parameter-form" @submit.prevent="generateSql">
              <div class="sql-parameter-scroll">
                <label v-for="name in names" :key="name">{{ name }}
                  <select v-if="sqlParameterOptions[name]" v-model="parameters[name]" required>
                    <option value="" disabled>请选择</option>
                    <option v-for="option in sqlParameterOptions[name]" :key="option" :value="option">{{ option }}</option>
                  </select>
                  <input v-else v-model="parameters[name]" required>
                </label>
              </div>
              <div class="actions">
                <button class="primary" :disabled="busy.sql">{{ busy.sql ? '生成中…' : '生成 SQL' }}</button>
                <button type="button" :disabled="!sqlDatabaseConfig || busy.sqlExecute" @click="executeSqlTemplate">{{ busy.sqlExecute ? '执行中…' : '执行 SQL' }}</button>
              </div>
            </form>
            <p v-else class="sql-empty-parameters">选择上方模板后填写参数</p>
          </div>
        </div>
        <div class="sql-output-panel">
          <div class="sql-output-header"><h2>生成结果</h2>
            <div class="actions" v-if="results.sql?.sql">
              <button @click="copyGeneratedSql">{{ copiedSql ? '已复制' : '复制 SQL' }}</button>
              <button @click="download(`${results.sql.environment}-preview.sql`, results.sql.sql, 'text/plain')">下载 SQL</button>
            </div>
          </div>
          <p v-if="errors.sql" role="alert">{{ errors.sql }}</p>
          <div v-if="errors.sqlExecute" class="sql-execution-error" role="alert">
            <strong>SQL 执行失败</strong><p>{{ errors.sqlExecute }}</p>
          </div>
          <div v-if="results.sqlExecute" class="sql-execution-result">
            <strong>执行完成：{{ results.sqlExecute.statements }} 条语句，影响 {{ results.sqlExecute.affected_rows }} 行</strong>
            <p v-if="results.sqlExecute.affected_rows === 0" class="sql-no-change">没有记录被修改。若脚本包含 UPDATE 或 DELETE，请检查用户 ID、目标环境和 WHERE 条件。</p>
            <ul v-if="results.sqlExecute.statement_results?.length" class="sql-statement-list">
              <li v-for="item in results.sqlExecute.statement_results" :key="item.number">
                第 {{ item.number }} 条：{{ item.kind === 'result' ? `返回结果，显示 ${item.rows_shown} 行` : item.kind === 'change' ? `影响 ${item.affected_rows} 行` : '未修改记录' }}
              </li>
            </ul>
            <div v-for="(set, index) in results.sqlExecute.result_sets" :key="index">
              <h3>结果 {{ index + 1 }}</h3>
              <div class="sql-result-table"><table><thead><tr><th v-for="column in set.columns" :key="column">{{ column }}</th></tr></thead>
                <tbody><tr v-for="(row, rowIndex) in set.rows" :key="rowIndex"><td v-for="column in set.columns" :key="column">{{ row[column] ?? 'NULL' }}</td></tr></tbody>
              </table></div>
              <p class="field-hint">最多显示前 100 行</p>
            </div>
          </div>
          <p v-if="results.sql?.sql" class="field-hint">目标环境：{{ results.sql.environment }}</p>
          <pre v-if="results.sql?.sql">{{ results.sql.sql }}</pre>
          <p v-else class="sql-output-empty">生成的脚本会显示在这里。</p>
        </div>
      </section>
      <KeepAlive>
        <DeviceInstall v-if="page === 'Android 安装' || page === 'iOS 安装'"
          class="panel" :key="page" :platform="page === 'Android 安装' ? 'android' : 'ios'" />
      </KeepAlive>
      <KeepAlive><AndroidLogs v-if="page === 'Android 日志'" /></KeepAlive>
      <KeepAlive><EventInspector v-if="page === '埋点核对'" /></KeepAlive>
      <dialog ref="sqlDialog" class="connection-dialog sql-editor-dialog" aria-labelledby="sql-editor-title">
        <form @submit.prevent="saveTemplate">
          <h2 id="sql-editor-title">{{ templateId ? '编辑 SQL 模板' : '新增 SQL 模板' }}</h2>
          <label>标题<input v-model="title" required placeholder="例如：战令每日档位调整"></label>
          <label>添加参数
            <span class="key-path-picker"><input v-model="sqlParameterName" placeholder="例如 userid">
              <button type="button" @click="addSqlParameter">添加声明</button></span>
          </label>
          <label>SQL<textarea v-model="sqlText" rows="15" spellcheck="false" placeholder="SET @userid = 123;"></textarea></label>
          <p class="field-hint">常量赋值或 @参数名=xxx; 会生成参数输入框；CASE 和子查询保持原样。邮件 SQL 的 @scenario 使用 @scenario IN (...) 中的字符串选项。</p>
          <p v-if="errors.sql" role="alert">{{ errors.sql }}</p>
          <div class="actions"><button class="primary" :disabled="busy.sql">保存模板</button>
            <button type="button" @click="sqlDialog.close()">取消</button></div>
        </form>
      </dialog>
      <dialog ref="sqlDatabaseDialog" class="connection-dialog" aria-labelledby="sql-database-title" @close="sqlDatabaseDraft.secret = ''; sqlDatabaseUrl = ''">
        <form @submit.prevent="saveSqlDatabaseConfig">
          <h2 id="sql-database-title">{{ currentProfile.name }} · 数据库连接</h2>
          <label>Navicat / MySQL 连接 URL（可选）
            <span class="key-path-picker"><input v-model="sqlDatabaseUrl" type="text" autocomplete="off" spellcheck="false" placeholder="mysql://user:password@127.0.0.1:3306/database">
              <button type="button" @click="importSqlDatabaseUrl">导入</button></span>
          </label>
          <p class="field-hint">支持 Navicat 的 navicat://conn.mysql URI，以及 mysql:// 或 mariadb:// URL。导入时会识别直连或 SSH 隧道。</p>
          <p v-if="sqlDatabaseNotice" class="field-hint" role="status">{{ sqlDatabaseNotice }}</p>
          <label>连接方式<select v-model="sqlDatabaseDraft.use_ssh">
            <option :value="false">数据库直连</option>
            <option :value="true">SSH 隧道</option>
          </select></label>
          <template v-if="sqlDatabaseDraft.use_ssh">
            <label>SSH 连接<select v-model="sqlDatabaseDraft.ssh_connection_id" required>
              <option value="">请选择已保存的 SSH 连接</option>
              <option v-for="item in sshConnections" :key="item.id" :value="item.id">{{ item.name }} · {{ item.user }}@{{ item.host }}</option>
            </select></label>
            <div class="actions">
              <button type="button" @click="openConnectionDialog(true, 'sql')">新增 SSH 连接</button>
              <button type="button" :disabled="!sshConnections.some(item => item.id === sqlDatabaseDraft.ssh_connection_id)" @click="openConnectionDialog(false, 'sql')">编辑当前 SSH 连接</button>
            </div>
            <p class="field-hint">SSH 连接在这里新增或编辑，保存后会自动选中；私钥可在连接弹窗内导入。</p>
          </template>
          <label>数据库主机<input v-model="sqlDatabaseDraft.host" required placeholder="127.0.0.1"></label>
          <label>数据库端口<input v-model.number="sqlDatabaseDraft.port" type="number" min="1" max="65535" required></label>
          <label>数据库名称<input v-model="sqlDatabaseDraft.name" required></label>
          <label>数据库用户<input v-model="sqlDatabaseDraft.user" required></label>
          <label>数据库密码<input v-model="sqlDatabaseDraft.secret" type="password" :placeholder="sqlDatabaseConfig?.password_saved ? '已保存；留空则不修改' : '请输入密码'"></label>
          <p class="field-hint">密码保存在本机 Windows 凭据管理器，不写入浏览器缓存或发行包。</p>
          <p v-if="sqlDatabaseError" role="alert">{{ sqlDatabaseError }}</p>
          <div class="actions"><button class="primary" :disabled="sqlDatabaseBusy">{{ sqlDatabaseBusy ? '保存中…' : '保存连接' }}</button>
            <button type="button" @click="sqlDatabaseDialog.close()">取消</button></div>
        </form>
      </dialog>
      <dialog ref="tournamentDialog" class="connection-dialog" aria-labelledby="tournament-config-title" @close="tournamentDraft.admin_password = ''">
        <form @submit.prevent="saveTournamentConfig">
          <h2 id="tournament-config-title">{{ currentProfile.name }} · {{ tournamentDialogMode === 'funding' ? '后台加钱配置' : '锦标赛接口配置' }}</h2>
          <p class="field-hint">按当前环境填写接口；参考项目的旧域名不会自动用于这里。</p>
          <label>后台登录接口 URL<input v-model.trim="tournamentDraft.login_url" type="url" required></label>
          <label>后台验证码接口 URL<input v-model.trim="tournamentDraft.captcha_url" type="url" required></label>
          <label>后台用户名<input v-model.trim="tournamentDraft.admin_user" required></label>
          <label>后台登录密码<input v-model="tournamentDraft.admin_password" type="password" :placeholder="tournamentConfig?.password_saved ? '已保存；留空则不修改' : '请输入后台密码'"></label>
          <label>后台加钱接口 URL<input v-model.trim="tournamentDraft.fund_url" type="url" placeholder="https://…/api/operationManage/user/UpdateUserAccount" required></label>
          <template v-if="tournamentDialogMode !== 'funding'">
            <label>游戏入口路径<input v-model.trim="tournamentDraft.game_url_path" required></label>
            <label>下注接口 URL<input v-model.trim="tournamentDraft.spin_url" type="url" placeholder="https://…/v1/slot/spin" required></label>
            <label>下注 Origin<input v-model.trim="tournamentDraft.spin_origin" type="url" placeholder="https://…" required></label>
            <div class="tournament-form">
            <label>游戏入口 ID<input v-model.number="tournamentDraft.game_id" type="number" min="1" required></label>
            <label>下注游戏 ID<input v-model.number="tournamentDraft.bet_game_id" type="number" min="1" required></label>
            <label>游戏渠道<input v-model.number="tournamentDraft.game_channel" type="number" min="1" required></label>
            <label>游戏入口 type<input v-model.number="tournamentDraft.game_type" type="number" min="1" required></label>
            <label>退出回调地址<input v-model.trim="tournamentDraft.exit_event" type="url" required></label>
            <label>收银回调地址<input v-model.trim="tournamentDraft.cash_event" type="url" required></label>
            <label>资源版本<input v-model.trim="tournamentDraft.res_version" placeholder="b14d1"></label>
            <label>币种<input v-model.trim="tournamentDraft.money_type" required></label>
            </div>
            <p class="field-hint">灰度接口已按抓包预填：游戏 ID 100001、渠道 1、下注地址和两个回调地址。下注使用重新登录后的用户 Token。</p>
          </template>
          <label>加钱成功码<input v-model.number="tournamentDraft.fund_success_code" type="number" required></label>
          <p class="field-hint">后台密码保存在 Windows 凭据管理器。程序会先取新验证码 ID 登录，获取管理 Token，再开始注册账号和加钱。</p>
          <p v-if="tournamentConfigError" role="alert">{{ tournamentConfigError }}</p>
          <div class="actions"><button class="primary" :disabled="tournamentConfigBusy">{{ tournamentConfigBusy ? '保存中…' : '保存配置' }}</button>
            <button type="button" @click="tournamentDialog.close()">取消</button></div>
        </form>
      </dialog>
      <dialog ref="linkDialog" class="connection-dialog" aria-labelledby="link-dialog-title" @close="editLink()">
        <form @submit.prevent="saveLink">
          <h2 id="link-dialog-title">{{ isTestApi ? (editingLink ? '编辑接口' : '新增接口') : (editingLink ? '编辑快捷链接' : '添加快捷链接') }}</h2>
          <label>名称<input v-model="link.title" required autofocus></label>
          <div v-if="isTestApi" class="api-method-grid">
            <label>请求方法<select v-model="link.method"><option>GET</option><option>POST</option></select></label>
            <label>接口路径<input v-model="link.url" placeholder="/v1/demo/get_code?email=test%40example.com" @paste="pasteTestApiPath" @change="parseTestApiPath(link.url)" required></label>
          </div>
          <label v-else>网址<input v-model="link.url" type="url" required></label>
          <label>分类<input v-model="link.category"></label>
          <fieldset>
            <legend>{{ isTestApi ? (link.method === 'POST' ? 'JSON 参数声明' : '查询参数声明') : '附加字段' }}</legend>
            <div v-for="(field, index) in link.fields" :key="index" :class="isTestApi ? 'api-field-row' : 'quick-link-field'">
              <label>字段名<input v-model="field.key" :placeholder="isTestApi ? '例如 email' : '例如账号或密码'" required></label>
              <label v-if="isTestApi">取值方式
                <select :value="field.runtime !== false ? 'runtime' : 'fixed'" @change="field.runtime = $event.target.value === 'runtime'">
                  <option value="runtime">运行时填写</option>
                  <option value="fixed">固定值</option>
                </select>
              </label>
              <label>{{ isTestApi && field.runtime !== false ? '默认值（可留空）' : '字段值' }}
                <input v-if="isTestApi" v-model="field.value" spellcheck="false">
                <textarea v-else v-model="field.value" rows="2" spellcheck="false"></textarea>
              </label>
              <button type="button" @click="link.fields.splice(index, 1)">移除字段</button>
            </div>
            <button type="button" @click="link.fields.push({ key: '', value: '' })">{{ isTestApi ? '声明参数' : '添加字段' }}</button>
          </fieldset>
          <p v-if="errors.links" role="alert">{{ errors.links }}</p>
          <div class="actions">
            <button type="submit">{{ editingLink || isTestApi ? '保存' : '添加链接' }}</button>
            <button type="button" @click="linkDialog.close()">取消</button>
          </div>
        </form>
      </dialog>
      <dialog ref="connectionDialog" class="connection-dialog" aria-labelledby="connection-dialog-title" @close="connectionDraft.secret = ''">
        <form @submit.prevent="saveConnection">
          <h2 id="connection-dialog-title">{{ editingConnectionId ? '编辑 SSH 连接' : '新增 SSH 连接' }}</h2>
          <label>连接名称<input v-model="connectionDraft.name" placeholder="例如 测试环境主机" required></label>
          <label>主机<input v-model="connectionDraft.host" required></label>
          <label>SSH 用户<input v-model="connectionDraft.user" required></label>
          <label>端口<input v-model.number="connectionDraft.port" type="number" min="1" max="65535" required></label>
          <label>认证方式
            <select v-model="connectionDraft.auth_type" @change="connectionDraft.secret = ''">
              <option value="key">私钥文件</option>
              <option value="password">SSH 密码</option>
            </select>
          </label>
          <label v-if="connectionDraft.auth_type === 'key'">SSH 私钥文件路径
            <span class="key-path-picker">
              <input v-model="connectionDraft.key_path" placeholder="C:\Users\用户名\.ssh\id_ed25519">
            </span>
          </label>
          <label v-if="connectionDraft.auth_type === 'key'">选用已导入的通用私钥
            <select :value="sshKeys.find(key => key.path === connectionDraft.key_path)?.id || ''" @change="selectSharedKey">
              <option value="">自定义路径或未选择</option>
              <option v-for="key in sshKeys" :key="key.id" :value="key.id">{{ key.name }}</option>
            </select>
          </label>
          <label v-if="connectionDraft.auth_type === 'key'">浏览私钥文件
            <input type="file" :disabled="choosingKey" @change="importConnectionKey">
          </label>
          <p v-if="connectionDraft.auth_type === 'key'" class="field-hint">{{ choosingKey ? '正在导入私钥…' : '可在左侧“SSH 私钥”中集中导入和管理。这里也可直接导入，或粘贴原文件路径。' }}</p>
          <label>{{ connectionDraft.auth_type === 'key' ? '私钥口令（如有）' : 'SSH 密码' }}
            <input v-model="connectionDraft.secret" type="password" autocomplete="new-password"
              :placeholder="editingConnectionId ? '留空则保留已保存的凭据' : ''">
          </label>
          <p class="field-hint">密码或私钥口令保存在当前 Windows 用户的凭据管理器中。</p>
          <p v-if="connectionError" role="alert">{{ connectionError }}</p>
          <div class="actions">
            <button type="submit" :disabled="choosingKey || savingConnection">保存连接</button>
            <button type="button" :disabled="savingConnection" @click="connectionDialog.close()">取消</button>
            <button v-if="editingConnectionId" type="button" :disabled="savingConnection" @click="deleteConnection">删除连接</button>
          </div>
        </form>
      </dialog>
    </main>
  </div>
</template>

<style>
:root {
  --ink: #172825;
  --muted: #526661;
  --line: #dbe5e1;
  --accent: #176b55;
  --surface: #fff;
  font: 14px/1.55 "Inter", "Segoe UI", "Microsoft YaHei UI", sans-serif;
  color: var(--ink);
  background: #edf3ef;
}
* { box-sizing: border-box; }
body { margin: 0; }
.layout { display: grid; grid-template-columns: 236px minmax(0, 1fr); min-height: 100vh; }
aside {
  position: sticky; top: 0; align-self: start; height: 100vh; overflow: auto;
  padding: 26px 16px; background: #142d27; color: #edf8f2;
}
.brand { display: flex; gap: 12px; align-items: center; margin: 0 5px 32px; font-size: 16px; }
.brand span {
  display: grid; place-items: center; width: 36px; height: 36px; border-radius: 10px;
  background: #a5e4be; color: #15372b; font: 700 16px ui-monospace, monospace;
}
.nav-group + .nav-group { margin-top: 23px; }
.nav-label { padding: 0 10px 6px; color: #a8c4b7; font-size: 12px; font-weight: 600; }
button, input, select, textarea { font: inherit; }
button {
  cursor: pointer; border: 1px solid var(--line); background: var(--surface);
  color: inherit; border-radius: 8px; padding: 9px 14px; font-weight: 600;
}
button:hover:enabled { background: #edf6f1; border-color: #a7c8b9; }
button:disabled { opacity: .52; cursor: default; }
button.primary, form button:not([type]), button[type="submit"] {
  background: var(--accent); border-color: var(--accent); color: white;
}
button.primary:hover:enabled, form button:not([type]):hover:enabled, button[type="submit"]:hover:enabled {
  background: #105741; border-color: #105741;
}
nav button {
  display: flex; width: 100%; gap: 9px; align-items: center; text-align: left;
  background: transparent; border-color: transparent; color: #d4e5dc; padding: 8px 10px;
}
nav button span { flex: 0 0 20px; text-align: center; color: #a5e4be; font-family: ui-monospace, monospace; }
nav button:hover:enabled { background: #234538; border-color: transparent; }
nav button[aria-current], nav button[aria-current]:hover:enabled {
  background: #294e40; border-color: #3c6455; color: #fff;
}
main { min-width: 0; width: 100%; max-width: 1040px; padding: 34px clamp(18px, 4vw, 54px) 54px; }
.registration-page { max-width: 1420px; }
.page-header {
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
  gap: 16px; margin-bottom: 22px;
}
h1 { margin: 0; font-size: clamp(24px, 3vw, 34px); line-height: 1.2; }
h2 { margin: 0 0 14px; font-size: 18px; }
.environment-picker { display: flex; align-items: center; margin: 0; white-space: nowrap; }
.environment-picker select { width: auto; max-width: min(200px, 42vw); min-width: 92px; }
main > section, main > .panel {
  min-width: 0; margin-bottom: 18px; padding: clamp(16px, 2.4vw, 28px);
  border: 1px solid var(--line); border-radius: 15px; background: var(--surface);
  box-shadow: 0 3px 12px #183b2b08;
}
.panel-header { display: flex; align-items: baseline; flex-wrap: wrap; gap: 8px 16px; margin-bottom: 20px; }
.panel-header h2 { margin: 0; }
.response-parser textarea { min-height: 190px; }
.response-summary { display: grid; grid-template-columns: minmax(100px, 1fr) minmax(0, 3fr); gap: 10px; margin: 18px 0; }
.response-summary > div { display: grid; gap: 4px; min-width: 0; padding: 12px 14px; border: 1px solid var(--line); border-radius: 9px; background: #f5faf7; }
.response-summary span { color: var(--muted); font-size: 12px; }
.response-summary strong { overflow-wrap: anywhere; }
.response-parser pre { max-height: 48vh; margin: 8px 0 0; white-space: pre-wrap; }
.quick-links-header { align-items: center; justify-content: space-between; }
.quick-links-header .actions { margin: 0; }
.connection-dialog {
  width: min(560px, calc(100vw - 32px)); max-height: min(88vh, 850px); overflow: auto;
  padding: 26px; border: 1px solid var(--line); border-radius: 15px;
  color: var(--ink); background: var(--surface); box-shadow: 0 20px 70px #10271d44;
}
.connection-dialog::backdrop { background: #10271db8; }
.connection-dialog h2 { margin-bottom: 18px; }
.field-hint { margin: -4px 0 14px; color: var(--muted); font-size: 12px; }
.environment-integrations { display: grid; gap: 10px; margin: 22px 0; }
.environment-integrations > div { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 12px; border: 1px solid var(--line); border-radius: 9px; background: #f8fbf9; }
.environment-integrations strong { min-width: 140px; }
.environment-integrations span { flex: 1 1 210px; min-width: 0; overflow-wrap: anywhere; color: var(--muted); font-size: 12px; }
.environment-integrations button { padding: 6px 10px; }
.environment-import { display: flex; align-items: center; gap: 8px; margin: 0; }
.environment-import input { width: min(280px, 50vw); background: white; }
.offset-builder { margin: 18px 0; padding: 16px; border: 1px solid var(--line); border-radius: 10px; background: #f5faf7; }
.offset-fields { display: grid; grid-template-columns: minmax(0, 2fr) minmax(140px, 1fr); gap: 12px; }
.offset-fields label { margin: 0; }
.offset-builder .actions { margin: 12px 0; }
.offset-builder .field-hint { margin: 0; }
.host-clock { margin-top: 22px; border: 1px solid #c8ded2; border-radius: 12px; overflow: hidden; background: #f8fcf9; }
.host-clock-main { display: flex; justify-content: space-between; align-items: end; flex-wrap: wrap; gap: 10px 20px; padding: 18px 20px; background: #eaf5ee; }
.host-clock-main span { display: block; color: var(--muted); font-size: 12px; }
.host-clock-main strong { display: block; font: 600 clamp(24px, 3vw, 32px)/1.3 Consolas, ui-monospace, monospace; letter-spacing: .025em; }
.host-clock-main .actions { margin: 0; }
.clock-zones { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }
.clock-zones > div { display: grid; align-content: start; gap: 6px; padding: 16px 20px; min-width: 0; }
.clock-zones > div + div { border-left: 1px solid var(--line); }
.clock-zones span, .clock-preview > span:first-child { color: var(--muted); font-size: 12px; font-weight: 600; }
.clock-zones code { overflow-wrap: anywhere; font-size: 13px; }
.clock-zones button { justify-self: start; }
.clock-preview { display: flex; flex-wrap: wrap; gap: 4px 16px; margin: -4px 0 14px; color: #355849; font-size: 12px; }
.clock-preview b { margin-right: 4px; }
.key-path-picker { display: flex; gap: 8px; min-width: 0; }
.key-path-picker input { flex: 1; }
.host-tabs { display: flex; flex-wrap: wrap; gap: 6px; border-bottom: 1px solid var(--line); margin-top: 12px; padding-bottom: 6px; }
.host-tabs button[aria-pressed="true"] { background: #12664f; border-color: #12664f; color: white; }
.host-time-form { margin-top: 14px; }
.ssh-key-list { display: grid; gap: 10px; margin: 0; }
.ssh-key-list li { justify-content: space-between; padding: 12px; border: 1px solid var(--line); border-radius: 9px; background: #f8fbf9; }
.ssh-key-list li > div { display: grid; gap: 4px; min-width: 0; }
.ssh-key-list code { overflow-wrap: anywhere; color: var(--muted); font-size: 12px; }
.ssh-key-list small { color: var(--muted); }
.endpoint { color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
label { display: grid; gap: 6px; margin: 14px 0; font-weight: 600; }
input, select, textarea {
  width: 100%; min-width: 0; padding: 9px 11px; border-radius: 8px;
  border: 1px solid #cbdad3; background: #f8fbf9; color: var(--ink); font-weight: 400;
}
textarea { resize: vertical; }
:focus-visible { outline: 2px solid #26876a; outline-offset: 2px; }
a { color: var(--accent); font-weight: 600; text-underline-offset: 3px; }
textarea, pre, dd, code { font-family: "IBM Plex Mono", Consolas, ui-monospace, monospace; }
pre { overflow: auto; padding: 14px; border-radius: 8px; background: #edf4f0; white-space: pre-wrap; overflow-wrap: anywhere; }
dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 7px 16px; }
dt, .password-note { color: var(--muted); }
dd { margin: 0; overflow-wrap: anywhere; }
.timestamp-results { align-items: center; }
.timestamp-results dd { display: grid; grid-template-columns: minmax(0, 19em) auto; align-items: center; gap: 8px; justify-content: start; }
.timestamp-results button { padding: 4px 8px; font-size: 12px; white-space: nowrap; }
[role="alert"] { color: #9f2d33; overflow-wrap: anywhere; }
li, .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 6px 0; }
ul { padding: 0; }
.link-list-heading { margin-top: 26px; }
.quick-links li { padding: 10px 0; border-bottom: 1px solid var(--line); }
.quick-links li > div { flex: 1 1 200px; min-width: 0; overflow-wrap: anywhere; }
.api-form-grid, .api-method-grid, .api-field-row { display: grid; gap: 10px; align-items: end; }
.api-form-grid { grid-template-columns: repeat(auto-fit, minmax(min(100%, 210px), 1fr)); }
.api-method-grid { grid-template-columns: minmax(85px, 105px) minmax(0, 1fr); }
.api-field-row { grid-template-columns: repeat(3, minmax(0, 1fr)) auto; margin-bottom: 10px; }
.api-method-grid label, .api-field-row label { margin: 0; min-width: 0; }
.api-method-grid input, .api-method-grid select, .api-field-row input, .api-field-row select, .api-field-row button { height: 38px; }
.test-api-panel .actions { align-items: center; }
.admin-order-table { overflow-x: auto; margin-top: 14px; }
.admin-order-table table { width: 100%; border-collapse: collapse; }
.admin-order-table th, .admin-order-table td { padding: 8px 12px; text-align: left; white-space: nowrap; border-bottom: 1px solid var(--line); }
.api-response pre { max-height: 360px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; }
.api-request-preview { margin-block: 14px 10px; }
.api-request-preview span { font-size: 13px; font-weight: 600; }
.api-request-preview p { margin: 5px 0 0; color: var(--muted); font-size: 13px; overflow-wrap: anywhere; }
@media (max-width: 520px) {
  .api-field-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.quick-link-fields { flex-wrap: wrap; }
.quick-link-field { display: flex; flex-wrap: wrap; align-items: end; gap: 8px; margin-bottom: 10px; }
.quick-link-field label { flex: 1 1 130px; }
.registration-controls { display: flex; align-items: end; flex-wrap: wrap; gap: 12px; }
.registration-controls label { margin: 0; flex: 0 1 160px; }
.registration-email-option { flex: 1 0 100%; display: flex; align-items: end; flex-wrap: wrap; gap: 12px; }
.registration-controls .registration-email-input { flex: 0 1 300px; }
.registration-sql-options { flex: 1 0 100%; padding: 12px 14px; border: 1px solid var(--line); border-radius: 10px; background: #f7faf8; }
.registration-controls .registration-sql-toggle { display: flex; width: fit-content; align-items: center; gap: 8px; font-weight: 600; }
.registration-sql-toggle input { width: auto; margin: 0; }
.registration-sql-fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; margin-top: 12px; }
.registration-controls .registration-sql-fields label { min-width: 0; flex: none; }
.registration-sql-database { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; margin-top: 12px; font-size: 13px; }
.registration-sql-database span { min-width: 0; overflow-wrap: anywhere; }
.registration-controls .registration-sql-database label { flex: 0 1 220px; }
.registration-sql-options .field-hint { margin: 10px 0 0; }
.batch-progress {
  margin-top: 22px; padding: 12px 14px; border-radius: 10px; background: #edf6f0; color: #294b3e;
}
.batch-progress div { display: flex; gap: 6px 18px; flex-wrap: wrap; }
.batch-progress progress { display: block; width: 100%; height: 10px; margin-top: 8px; accent-color: var(--accent); }
.password-note { font-size: 13px; }
.copy-format { color: var(--muted); font-size: 12px; }
.registration-results {
  max-height: min(48vh, 480px); overflow: auto; scrollbar-gutter: stable;
  border: 1px solid var(--line); border-radius: 10px;
}
.registration-results table { width: 100%; border-collapse: collapse; font-size: 13px; }
.registration-results th, .registration-results td { padding: 10px 12px; text-align: left; vertical-align: top; }
.registration-results th { background: #eef4f0; color: #39554a; white-space: nowrap; }
.registration-results thead th { position: sticky; top: 0; z-index: 1; }
.registration-results td { border-top: 1px solid var(--line); }
.registration-results tbody tr:hover { background: #f6faf7; }
.registration-results code { white-space: nowrap; }
.registration-results th:last-child, .registration-results td:last-child { text-align: right; }
.registration-results details { min-width: 122px; }
.registration-results summary { cursor: pointer; font-weight: 600; }
.registration-results textarea { margin-top: 8px; }
.status-success { color: #176349; }
.status-failure { color: #9f2d33; }
.sql-workspace { display: grid; gap: 14px; padding: 20px; }
.sql-columns { display: grid; grid-template-columns: minmax(0, 1fr); gap: 0; min-width: 0; }
.sql-list-panel, .sql-generate-panel, .sql-output-panel { min-width: 0; }
.sql-list-panel h2, .sql-generate-panel h2, .sql-output-panel h2 { margin: 0 0 10px; }
.sql-generate-panel { margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--line); }
.sql-output-panel { padding-top: 14px; border-top: 1px solid var(--line); }
.sql-template-list {
  display: grid; align-content: start; gap: 3px; max-height: 150px; margin: 8px 0; padding: 4px;
  overflow: auto; border: 1px solid var(--line); border-radius: 9px; background: #fff;
}
.sql-template-list button { width: 100%; text-align: left; border: 0; background: transparent; }
.sql-template-list button:hover, .sql-template-list button.selected { background: #e6f2eb; }
.sql-template-list p, .sql-output-empty, .sql-empty-parameters { margin: 12px; color: var(--muted); font-size: 13px; }
.sql-list-actions { margin: 8px 0 0; }
.sql-list-actions button { padding: 7px 10px; }
.sql-import-options { margin-top: 8px; font-size: 13px; }
.sql-import-options summary { cursor: pointer; color: var(--accent); font-weight: 600; }
.sql-import-options label { margin: 10px 0 0; }
.sql-selected { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; margin: 0 0 8px; }
.sql-selected small { color: var(--muted); }
.sql-selected strong { overflow-wrap: anywhere; }
.sql-generate-panel > label { margin: 8px 0; }
.sql-generate-panel > .field-hint { margin: 4px 0 10px; }
.sql-database-row { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin: 8px 0; font-size: 13px; }
.sql-database-row button { padding: 7px 10px; }
.sql-parameter-form { display: grid; gap: 10px; }
.sql-parameter-scroll { max-height: 220px; overflow: auto; scrollbar-gutter: stable; }
.sql-parameter-scroll label { margin: 0 0 8px; }
.sql-parameter-form > button { justify-self: start; }
.sql-output-header { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.sql-output-header .actions { margin: 0; }
.sql-output-panel pre { max-height: 260px; margin-bottom: 0; overflow: auto; white-space: pre; }
.sql-execution-result { margin: 12px 0; padding: 14px; border: 1px solid var(--line); border-radius: 9px; background: #edf6f0; }
.sql-execution-error { margin: 12px 0; padding: 12px 14px; border: 1px solid #e3a9ab; border-radius: 9px; background: #fff1f1; }
.sql-execution-error p { margin: 5px 0 0; white-space: pre-wrap; }
.sql-no-change { margin: 8px 0; color: #8a5919; }
.sql-statement-list { display: grid; gap: 3px; margin: 8px 0 0; padding-left: 20px; color: #466057; font-size: 12px; }
.sql-statement-list li { display: list-item; margin: 0; }
.sql-execution-result h3 { font-size: 14px; }
.sql-result-table { overflow: auto; }
.sql-result-table table { border-collapse: collapse; min-width: 100%; background: white; font-size: 12px; }
.sql-result-table th, .sql-result-table td { border: 1px solid var(--line); padding: 7px 9px; text-align: left; white-space: nowrap; }
.sql-editor-dialog { width: min(760px, calc(100vw - 32px)); }
.sql-editor-dialog textarea { min-height: 280px; }
.tournament-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 0 12px; }
.tournament-form label { margin: 8px 0; }
.tournament-submit { display: flex; align-items: end; padding-bottom: 8px; }
.tournament-results { margin-top: 22px; }
.tournament-log { max-height: 360px; overflow: auto; margin-top: 16px; padding: 14px; border: 1px solid var(--line); border-radius: 10px; background: #f7faf8; scrollbar-gutter: stable; }
.tournament-log h3 { margin: 0 0 10px; font-size: 15px; }
.tournament-log-account + .tournament-log-account { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--line); }
.tournament-log-account pre { margin: 7px 0 0; background: #fff; font-size: 12px; line-height: 1.7; }
.existing-spin-log { min-height: 130px; max-height: 420px; font-family: "IBM Plex Mono", Consolas, ui-monospace, monospace; font-size: 13px; line-height: 1.85; }
@media (max-width: 760px) {
  .layout { grid-template-columns: minmax(0, 1fr); }
  aside { position: static; height: auto; padding: 16px; }
  .brand { margin-bottom: 12px; }
  nav { display: flex; gap: 12px; overflow-x: auto; }
  .nav-group { flex: 0 0 auto; }
  .nav-group + .nav-group { margin-top: 0; }
  main { padding-top: 22px; }
  .clock-zones { grid-template-columns: minmax(0, 1fr); }
  .clock-zones > div + div { border-left: 0; border-top: 1px solid var(--line); }
  .offset-fields { grid-template-columns: minmax(0, 1fr); }
}
</style>
