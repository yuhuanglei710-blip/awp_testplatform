import { listPackages, savePackage } from './cache'
import { request } from './local'

export const defaultTestApiTemplates = [{
  id: 'dev-email-get-code', title: '测试机邮箱验证码接口', category: '账号',
  url: '/v1/demo/get_code', fields: [{ key: 'email', value: '', runtime: true }, { key: 't', value: '0', runtime: false }],
}]

const prefix = 'test-tool:'
const keys = ['sql-templates', 'ssh-command-sets', 'links', 'ssh-mail-time-types', 'test-api-templates']
const platforms = ['android', 'ios']
const reusableSettings = [
  'sql-database-configs', 'tournament-configs', 'existing-spin-configs',
  'android:attribution-history', 'ios:attribution-history',
  'android:package', 'ios:package', 'ssh-mail-time-type', 'host-offset-hours',
]
const manifestUrl = '/distribution-cache/manifest.json'

function read(key) {
  const value = JSON.parse(localStorage.getItem(prefix + key))
  return Array.isArray(value) ? value : (key === 'test-api-templates' ? defaultTestApiTemplates : [])
}

export async function buildDistribution() {
  const entries = (await Promise.all(platforms.map(listPackages))).flat()
  const packages = entries.map(({ id, platform, file, savedAt, note }) => ({
    id, platform, name: file.name, size: file.size, savedAt, note,
  }))
  const libraries = Object.fromEntries(keys.map(key => [key, read(key)]))
  const snapshot = {
    version: 1, libraries, packages,
    settings: Object.fromEntries(reusableSettings.map(key => [key, JSON.parse(localStorage.getItem(prefix + key))])),
    sshConnections: read('ssh-connections'),
    selectedConnection: JSON.parse(localStorage.getItem(prefix + 'ssh-selected-connection')),
    environments: JSON.parse(localStorage.getItem('test-tool-environments')),
  }
  const { token } = await request('distribution/start', snapshot)
  try {
    const chunkSize = 16 * 1024 * 1024
    for (const [index, { file }] of entries.entries()) {
      for (let offset = 0; offset < file.size; offset += chunkSize) {
        const query = new URLSearchParams({ token, index, offset })
        let bytes
        try {
          bytes = await file.slice(offset, offset + chunkSize).arrayBuffer()
        } catch {
          throw new Error(`无法读取缓存的安装包 ${file.name}，请重新选择原安装包后再打包。`)
        }
        await request('distribution/chunk?' + query, {}, new Blob([bytes]))
      }
    }
    return await request('distribution/finish', { token })
  } catch (error) {
    await request('distribution/cancel', { token }).catch(() => {})
    throw error
  }
}

export async function importDistributionCache() {
  const response = await fetch(manifestUrl, { cache: 'no-store' })
  if (response.status === 404) return
  if (!response.ok) throw new Error('无法读取分发缓存清单。')
  const manifest = await response.json()
  if (manifest.version !== 1 || !/^[a-f0-9]{32}$/.test(manifest.id)) {
    throw new Error('分发缓存清单格式无效。')
  }
  const marker = prefix + 'distribution:' + manifest.id
  if (localStorage.getItem(marker)) return

  if (manifest.packages.length) {
    const existing = new Set((await Promise.all(platforms.map(listPackages))).flat().map(item => item.id))
    for (const item of manifest.packages) {
      if (existing.has(item.id)) continue
      if (!/^[0-9]+\.(apk|ipa)$/.test(item.asset)) throw new Error('分发安装包名称无效。')
      const response = await fetch('/distribution-cache/' + item.asset)
      if (!response.ok) throw new Error(`无法读取安装包 ${item.name}。`)
      const blob = await response.blob()
      if (blob.size !== item.size) throw new Error(`安装包 ${item.name} 不完整。`)
      const { id, platform, name, savedAt, note } = item
      await savePackage({ id, platform, savedAt, note, file: new File([blob], name) })
      existing.add(id)
    }
  }

  const quickLinksKey = prefix + 'links'
  const shortcuts = read('links')
  if (shortcuts.some(item => item.id === 'dev-email-get-code')) {
    localStorage.setItem(quickLinksKey, JSON.stringify(shortcuts.filter(item => item.id !== 'dev-email-get-code')))
  }
  for (const key of keys) {
    const current = read(key)
    const identity = key === 'sql-templates' ? 'template_id' : 'id'
    const merged = new Map((manifest.libraries[key] ?? []).filter(item => key !== 'links' || item.id !== 'dev-email-get-code').map(item => [item[identity], item]))
    for (const item of current) merged.set(item[identity], item)
    localStorage.setItem(prefix + key, JSON.stringify([...merged.values()]))
  }
  const { connections } = await request('distribution/ssh', { id: manifest.id })
  const mergedConnections = new Map(connections.map(item => [item.id, item]))
  for (const item of read('ssh-connections')) {
    if (!manifest.preferBundledSsh || !mergedConnections.has(item.id)) mergedConnections.set(item.id, item)
  }
  if (connections.length) {
    localStorage.setItem(prefix + 'ssh-connections', JSON.stringify([...mergedConnections.values()]))
    const selectionKey = prefix + 'ssh-selected-connection'
    if (!localStorage.getItem(selectionKey) && mergedConnections.has(manifest.selectedConnection)) {
      localStorage.setItem(selectionKey, JSON.stringify(manifest.selectedConnection))
    }
  }
  if (manifest.environments && !localStorage.getItem('test-tool-environments')) {
    localStorage.setItem('test-tool-environments', JSON.stringify(manifest.environments))
  }
  for (const key of reusableSettings) {
    const value = manifest.settings?.[key]
    if (value != null && localStorage.getItem(prefix + key) === null) {
      localStorage.setItem(prefix + key, JSON.stringify(value))
    }
  }
  localStorage.setItem(marker, '1')
}
