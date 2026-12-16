<script setup>
import { computed, onMounted, ref } from 'vue'
import { cachedRef, deletePackage, listPackages, savePackage } from './cache'
import { request, webUrl, newLocalId } from './local'

const { platform } = defineProps({ platform: String })
const devices = ref([])
const device = ref('')
const packages = ref([])
const temporaryFile = ref(null)
const packageId = cachedRef(platform + ':package', '')
const file = computed(() => temporaryFile.value ?? packages.value.find(item => item.id === packageId.value)?.file)
const preferredDevice = cachedRef(platform + ':device', '')
const attribution = cachedRef(platform + ':attribution', '')
const attributionHistory = cachedRef(platform + ':attribution-history', [])
const savedAttributions = computed(() => attributionHistory.value.map(item =>
  typeof item === 'string' ? { url: item, packageId: '' } : item,
))
const standaloneAttributions = computed(() => savedAttributions.value.filter(item =>
  !packages.value.some(entry => entry.id === item.packageId),
))
const busy = ref(false)
const message = ref('')
const caching = ref(true)
const cacheMessage = ref('')
const editingPackageId = ref('')
const noteDraft = ref('')
const linkDrafts = ref([])
const packageDialog = ref(null)
const editError = ref('')
const extension = platform === 'android' ? '.apk' : '.ipa'

onMounted(async () => {
  refresh()
  const previousUrl = webUrl(attribution.value)
  if (previousUrl && !savedAttributions.value.some(item => item.url === previousUrl)) rememberAttribution(previousUrl, '')
  try {
    packages.value = (await listPackages(platform)).sort((a, b) => b.savedAt - a.savedAt)
    if (!packages.value.some(item => item.id === packageId.value)) packageId.value = packages.value[0]?.id ?? ''
    if (packageId.value) attribution.value = linksForPackage(packageId.value)[0]?.url ?? ''
  } catch {
    cacheMessage.value = '无法读取安装包缓存，请重新选择文件。'
  } finally {
    caching.value = false
  }
})

async function selectPackage(event) {
  const selected = event.target.files[0]
  event.target.value = ''
  if (!selected) return
  if (!selected.name.toLowerCase().endsWith(extension)) {
    cacheMessage.value = '请选择 ' + extension + ' 文件'
    return
  }
  const id = newLocalId()
  const entry = { id, platform, file: selected, savedAt: Date.now(), note: '' }
  caching.value = true
  cacheMessage.value = ''
  try {
    await savePackage(entry)
    packages.value.unshift(entry)
    packageId.value = id
    temporaryFile.value = null
    attribution.value = ''
  } catch {
    temporaryFile.value = selected
    cacheMessage.value = '浏览器无法缓存这个安装包，当前页面仍可安装。'
  } finally {
    caching.value = false
  }
}

async function removePackage(id) {
  caching.value = true
  cacheMessage.value = ''
  try {
    await deletePackage(id)
    packages.value = packages.value.filter(item => item.id !== id)
    if (editingPackageId.value === id) packageDialog.value?.close()
    const removedUrls = new Set(savedAttributions.value.filter(item => item.packageId === id).map(item => item.url))
    attributionHistory.value = savedAttributions.value.filter(item => item.packageId !== id)
    if (packageId.value === id) {
      packageId.value = packages.value[0]?.id ?? ''
      attribution.value = packageId.value ? linksForPackage(packageId.value)[0]?.url ?? '' : ''
    } else if (removedUrls.has(webUrl(attribution.value)) &&
        !savedAttributions.value.some(item => item.url === webUrl(attribution.value))) {
      attribution.value = ''
    }
  } catch {
    cacheMessage.value = '无法删除已缓存的安装包。'
  } finally {
    caching.value = false
  }
}

function linksForPackage(id) {
  return savedAttributions.value.filter(item => item.packageId === id)
}

function usePackage(entry) {
  packageId.value = entry.id
  temporaryFile.value = null
  attribution.value = linksForPackage(entry.id)[0]?.url ?? ''
}

function editPackage(entry) {
  editingPackageId.value = entry.id
  noteDraft.value = entry.note || ''
  linkDrafts.value = linksForPackage(entry.id).map(item => item.url)
  editError.value = ''
  packageDialog.value?.showModal()
}

async function savePackageEdit() {
  if (caching.value) return
  const entry = packages.value.find(item => item.id === editingPackageId.value)
  if (!entry) return
  const urls = linkDrafts.value.map(value => value.trim()).filter(Boolean)
  const normalized = urls.map(webUrl)
  if (normalized.some(url => !url)) {
    editError.value = '请输入有效的 HTTP 或 HTTPS 归因链接。'
    return
  }
  const note = noteDraft.value.trim()
  const updated = { ...entry, note }
  caching.value = true
  editError.value = ''
  try {
    await savePackage(updated)
    packages.value = packages.value.map(item => item.id === entry.id ? updated : item)
    const previous = linksForPackage(entry.id).map(item => item.url)
    const unique = [...new Set(normalized)]
    attributionHistory.value = [
      ...unique.map(url => ({ url, packageId: entry.id })),
      ...savedAttributions.value.filter(item => item.packageId !== entry.id &&
        (item.packageId || !unique.includes(item.url))),
    ]
    if (packageId.value === entry.id && previous.includes(webUrl(attribution.value)) &&
        !unique.includes(webUrl(attribution.value))) attribution.value = unique[0] ?? ''
    packageDialog.value?.close()
    editingPackageId.value = ''
    noteDraft.value = ''
  } catch {
    editError.value = '安装包信息保存失败，请重试。'
  } finally {
    caching.value = false
  }
}

function rememberAttribution(url, id) {
  attributionHistory.value = [{ url, packageId: id }, ...savedAttributions.value.filter(item =>
    item.url !== url || (item.packageId !== id && item.packageId !== ''),
  )]
}

function applyAttribution(entry) {
  attribution.value = entry.url
  packageId.value = ''
  temporaryFile.value = null
}

function removeAttribution(entry) {
  attributionHistory.value = savedAttributions.value.filter(item =>
    item.url !== entry.url || item.packageId !== entry.packageId,
  )
  if (webUrl(attribution.value) === entry.url &&
      !attributionHistory.value.some(item => item.url === entry.url)) attribution.value = ''
}

function saveAttribution() {
  const url = webUrl(attribution.value)
  if (!url) {
    message.value = '请输入有效的 HTTP 或 HTTPS 归因链接。'
    return
  }
  const id = temporaryFile.value ? '' : packageId.value
  rememberAttribution(url, id)
  message.value = id ? '安装包和归因链接已一起保存。' : '归因链接已保存。'
}

async function run(action) {
  if (busy.value) return
  busy.value = true
  message.value = ''
  try {
    await action()
  } catch (error) {
    message.value = error.message
  } finally {
    busy.value = false
  }
}

function refresh() {
  return run(async () => {
    const result = await request(platform + '/devices')
    devices.value = result.devices
    device.value = devices.value.find(item => item.id === preferredDevice.value)?.id ?? devices.value[0]?.id ?? ''
    if (!preferredDevice.value) preferredDevice.value = device.value
    if (!device.value) message.value = '未检测到可用设备'
  })
}

function install(withAttribution = false) {
  if (caching.value) return
  return run(async () => {
    if (!file.value?.name.toLowerCase().endsWith(extension)) {
      throw new Error('请选择 ' + extension + ' 文件')
    }
    const selectedFile = file.value
    const installPath = platform + '/install?device=' + encodeURIComponent(device.value)
    if (withAttribution) await openAttribution(true)
    let result = await request(installPath, {}, selectedFile)
    if (platform === 'android' && result.conflict_package) {
      const packageName = result.conflict_package
      if (!window.confirm(`设备上已有同包名应用 ${packageName}，签名与新安装包不兼容。\n是否卸载旧包后安装新包？卸载会清除旧应用的本地数据。`)) {
        message.value = `已取消安装，旧应用 ${packageName} 未卸载。`
        return
      }
      result = await request(installPath + '&replace_incompatible=1', {}, selectedFile)
      if (result.conflict_package) throw new Error('仍未能替换旧应用，请检查设备后重试。')
    }
    message.value = result.output || '安装完成'
  })
}

async function openAttribution(withPackage = false) {
  const url = webUrl(attribution.value)
  if (!url) throw new Error('请输入有效的 HTTP 或 HTTPS 归因链接。')
  const result = await request(platform + '/attribution', { device: device.value, url })
  rememberAttribution(url, withPackage && !temporaryFile.value ? packageId.value : '')
  message.value = result.output
}
</script>

<template>
  <form @submit.prevent="install()">
    <button type="button" :disabled="busy" @click="refresh">刷新设备</button>
    <label>设备
      <select v-model="device" required :disabled="busy" @change="preferredDevice = device">
        <option disabled value="">请选择设备</option>
        <option v-for="item in devices" :key="item.id" :value="item.id">
          {{ item.name }}{{ item.id === item.name ? '' : ' · ' + item.id }}
        </option>
      </select>
    </label>
    <label>安装包
      <input type="file" :accept="extension" :disabled="busy || caching" @change="selectPackage">
    </label>
    <details open class="device-history">
      <summary>安装包与归因缓存（{{ packages.length + standaloneAttributions.length }}）</summary>
      <p v-if="!packages.length && !standaloneAttributions.length && !caching">选择安装包或保存归因链接后会自动加入列表。</p>
      <ul v-else>
        <li v-for="entry in packages" :key="entry.id" class="package-entry">
          <div class="package-info">
            <code class="package-name">{{ entry.file.name }}</code>
            <span class="package-note">备注：{{ entry.note || '无' }} · 归因链接：{{ linksForPackage(entry.id).length ? '有' : '无' }}</span>
          </div>
          <span>{{ (entry.file.size / 1024 ** 2).toFixed(1) }} MB</span>
          <span>{{ new Date(entry.savedAt).toLocaleString() }}</span>
          <button type="button" :disabled="busy || caching" @click="editPackage(entry)">编辑</button>
          <button type="button" :disabled="busy || caching || (!temporaryFile && packageId === entry.id)"
            @click="usePackage(entry)">{{ !temporaryFile && packageId === entry.id ? '当前使用' : '使用' }}</button>
          <button type="button" :disabled="busy || caching" @click="removePackage(entry.id)">删除</button>
        </li>
        <li v-for="entry in standaloneAttributions" :key="JSON.stringify([entry.url, entry.packageId])" class="package-entry">
          <div class="package-info">
            <span>仅归因链接</span>
            <code class="package-name">{{ entry.url }}</code>
          </div>
          <button type="button" :disabled="busy || caching" @click="applyAttribution(entry)">填入链接</button>
          <button type="button" :disabled="busy || caching" @click="removeAttribution(entry)">删除</button>
        </li>
      </ul>
      <p v-if="temporaryFile" class="package-name">当前临时文件 {{ temporaryFile.name }}</p>
    </details>
    <p v-if="caching" role="status">正在处理安装包缓存…</p>
    <p v-if="cacheMessage" role="alert">{{ cacheMessage }}</p>
    <label>归因链接<input v-model="attribution" :disabled="busy" placeholder="https://"></label>
    <button type="button" :disabled="busy || caching || !attribution" @click="saveAttribution">
      {{ packageId && !temporaryFile ? '一起保存安装包和归因链接' : '保存归因链接' }}
    </button>
    <button :disabled="busy || caching || !device || !file">安装</button>
    <button type="button" :disabled="busy || !device || !attribution" @click="run(() => openAttribution(true))">打开归因链接</button>
    <button type="button" :disabled="busy || caching || !device || !file || !attribution" @click="install(true)">归因后安装</button>
    <pre v-if="message" role="status">{{ message }}</pre>
    <dialog ref="packageDialog" class="package-dialog" @keydown.enter.prevent="savePackageEdit">
      <h3>编辑安装包</h3>
      <p class="package-name">{{ packages.find(item => item.id === editingPackageId)?.file.name }}</p>
      <label>备注
        <input v-model="noteDraft" type="text" maxlength="160" placeholder="例如：测试包、不执行归因">
      </label>
      <div class="package-links">
        <strong>归因链接</strong>
        <span v-if="!linkDrafts.length" class="package-note">无</span>
        <div v-for="(_, index) in linkDrafts" :key="index" class="package-link-row">
          <input v-model="linkDrafts[index]" type="url" aria-label="归因链接" placeholder="https://">
          <button type="button" :disabled="caching" @click="linkDrafts.splice(index, 1)">移除</button>
        </div>
        <button type="button" :disabled="caching" @click="linkDrafts.push('')">添加链接</button>
      </div>
      <p v-if="editError" role="alert">{{ editError }}</p>
      <div class="package-dialog-actions">
        <button type="button" :disabled="caching" @click="savePackageEdit">保存</button>
        <button type="button" :disabled="caching" @click="packageDialog?.close()">取消</button>
      </div>
    </dialog>
  </form>
</template>

<style scoped>
.package-name { min-width: 0; overflow-wrap: anywhere; }
.package-entry { align-items: center; }
.package-info { display: grid; flex: 1 1 220px; gap: 3px; min-width: 0; }
.package-note { color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
.device-history { margin: 12px 0 18px; padding: 10px 12px; border: 1px solid var(--line); border-radius: 8px; }
.device-history summary { cursor: pointer; font-weight: 600; }
.device-history li + li { border-top: 1px solid var(--line); padding-top: 6px; }
.package-dialog { width: min(640px, calc(100vw - 32px)); max-height: calc(100vh - 40px); overflow: auto; border: 1px solid var(--line); border-radius: 12px; padding: 22px; }
.package-dialog::backdrop { background: #102b2870; }
.package-dialog h3 { margin: 0 0 8px; }
.package-dialog label, .package-links { display: grid; gap: 8px; margin: 16px 0; }
.package-link-row { display: flex; gap: 8px; }
.package-link-row input { min-width: 0; flex: 1; }
.package-dialog-actions { display: flex; gap: 8px; justify-content: flex-end; }
</style>
