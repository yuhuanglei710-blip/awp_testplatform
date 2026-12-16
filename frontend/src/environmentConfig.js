let values = {}

export async function loadEnvironmentConfig() {
  const response = await fetch('/api/environment/config', { method: 'POST',
    headers: { 'Content-Type': 'application/json' }, body: '{}' })
  if (!response.ok) throw new Error('无法读取环境配置')
  values = (await response.json()).values
}

export function environmentValue(value) {
  for (const [source, target] of Object.entries(values).sort((a, b) => b[0].length - a[0].length)) {
    value = value.split(source).join(target)
  }
  return value
}
