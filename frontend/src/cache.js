import { ref, watch } from 'vue'

export function cachedRef(key, fallback) {
  const storageKey = 'test-tool:' + key
  let saved
  try {
    saved = JSON.parse(localStorage.getItem(storageKey))
  } catch {
    // Storage may be unavailable or contain invalid JSON.
  }
  const value = ref(saved ?? fallback)
  watch(value, next => {
    try {
      localStorage.setItem(storageKey, JSON.stringify(next))
    } catch {
      // The current session can still use the value.
    }
  }, { deep: true, flush: 'sync' })
  return value
}

function openPackages() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('test-tool-packages', 2)
    request.onupgradeneeded = () => {
      const library = request.result.createObjectStore('library', { keyPath: 'id' })
      library.createIndex('platform', 'platform')
      if (!request.result.objectStoreNames.contains('packages')) return
      const legacy = request.transaction.objectStore('packages')
      for (const platform of ['android', 'ios']) {
        const previous = legacy.get(platform)
        previous.onsuccess = () => {
          const file = previous.result
          if (!file) return
          library.add({ id: platform + ':previous', platform, file, savedAt: Date.now() })
          legacy.delete(platform)
        }
      }
    }
    request.onsuccess = () => {
      request.result.onversionchange = () => request.result.close()
      resolve(request.result)
    }
    request.onerror = () => reject(request.error)
  })
}

async function accessPackages(mode, action) {
  const database = await openPackages()
  try {
    return await new Promise((resolve, reject) => {
      const transaction = database.transaction('library', mode)
      const request = action(transaction.objectStore('library'))
      transaction.oncomplete = () => resolve(request.result)
      transaction.onabort = () => reject(transaction.error || request.error)
    })
  } finally {
    database.close()
  }
}

export const listPackages = platform => accessPackages('readonly', store => store.index('platform').getAll(platform))
export const savePackage = entry => accessPackages('readwrite', store => store.put(entry))
export const deletePackage = id => accessPackages('readwrite', store => store.delete(id))
