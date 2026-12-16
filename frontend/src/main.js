import { createApp } from 'vue'
import { loadEnvironmentConfig } from './environmentConfig'
import { importDistributionCache } from './distributionCache'

try {
  await importDistributionCache()
} catch (error) {
  const message = document.createElement('p')
  message.setAttribute('role', 'alert')
  message.textContent = '分发缓存导入失败，可刷新重试。' + error.message
  document.body.prepend(message)
}

await loadEnvironmentConfig()
const { default: App } = await import('./App.vue')
createApp(App).mount('#app')
