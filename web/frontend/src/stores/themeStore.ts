import { computed, ref } from 'vue'

export type ThemeMode = 'light' | 'dark' | 'auto'

const STORAGE_KEY = 'jshs.theme_mode'

const currentMode = ref<ThemeMode>('light')
const isSystemDark = ref(false)

function checkSystemDark(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false
  return window.matchMedia('(prefers-color-scheme: dark)').matches
}

export const isDarkMode = computed<boolean>(() => {
  if (currentMode.value === 'dark') return true
  if (currentMode.value === 'light') return false
  return isSystemDark.value
})

export const themeMode = computed<ThemeMode>(() => currentMode.value)

export function applyTheme(mode: ThemeMode): void {
  currentMode.value = mode
  if (typeof window !== 'undefined') {
    window.localStorage.setItem(STORAGE_KEY, mode)
    const effectiveDark = isDarkMode.value
    const root = document.documentElement
    root.setAttribute('data-theme', effectiveDark ? 'dark' : 'light')
    root.classList.toggle('theme-dark', effectiveDark)
    const themeColor = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]')
    if (themeColor)
      themeColor.content = getComputedStyle(root).getPropertyValue('--ui-sidebar').trim() || themeColor.content
  }
}

export function toggleTheme(): void {
  const nextMode: ThemeMode = isDarkMode.value ? 'light' : 'dark'
  applyTheme(nextMode)
}

export function initTheme(): void {
  if (typeof window === 'undefined') return
  isSystemDark.value = checkSystemDark()

  if (window.matchMedia) {
    const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)')
    mediaQuery.addEventListener('change', (event) => {
      isSystemDark.value = event.matches
      if (currentMode.value === 'auto') {
        applyTheme('auto')
      }
    })
  }

  const saved = window.localStorage.getItem(STORAGE_KEY) as ThemeMode | null
  if (saved === 'dark' || saved === 'light' || saved === 'auto') {
    applyTheme(saved)
  } else {
    applyTheme('light')
  }
}
