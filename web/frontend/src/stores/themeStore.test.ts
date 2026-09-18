import { beforeEach, describe, expect, it } from 'vitest'
import {
  applyTheme,
  initTheme,
  isDarkMode,
  themeMode,
  toggleTheme,
} from './themeStore'

describe('themeStore', () => {
  beforeEach(() => {
    window.localStorage.clear()
    document.documentElement.removeAttribute('data-theme')
    document.documentElement.classList.remove('theme-dark')
  })

  it('initializes and switches theme mode correctly', () => {
    applyTheme('dark')
    expect(themeMode.value).toBe('dark')
    expect(isDarkMode.value).toBe(true)
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    expect(document.documentElement.classList.contains('theme-dark')).toBe(true)
    expect(window.localStorage.getItem('jshs.theme_mode')).toBe('dark')

    applyTheme('light')
    expect(themeMode.value).toBe('light')
    expect(isDarkMode.value).toBe(false)
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    expect(document.documentElement.classList.contains('theme-dark')).toBe(false)
  })

  it('toggles theme between light and dark', () => {
    applyTheme('light')
    toggleTheme()
    expect(isDarkMode.value).toBe(true)
    toggleTheme()
    expect(isDarkMode.value).toBe(false)
  })

  it('initializes theme from localStorage', () => {
    window.localStorage.setItem('jshs.theme_mode', 'dark')
    initTheme()
    expect(themeMode.value).toBe('dark')
    expect(isDarkMode.value).toBe(true)
  })

  it('defaults to the light workspace when no preference is saved', () => {
    initTheme()
    expect(themeMode.value).toBe('light')
    expect(isDarkMode.value).toBe(false)
  })
})
