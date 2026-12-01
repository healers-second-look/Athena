import { createContext, useContext, useEffect } from 'react'
import { usePersistentState } from '../hooks/usePersistentState.js'

const ThemeContext = createContext({ theme: 'light', setTheme: () => {} })

const THEMES = ['light', 'dark', 'high-contrast']

export function ThemeProvider({ children }) {
  const [theme, setTheme] = usePersistentState('ws-theme', null)

  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get('_theme')
    if (q && THEMES.includes(q)) {
      document.documentElement.setAttribute('data-theme', q)
      if (!theme) setTheme(q)
      return
    }
    if (theme) {
      document.documentElement.setAttribute('data-theme', theme)
      return
    }
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
    const initial = prefersDark ? 'dark' : 'light'
    document.documentElement.setAttribute('data-theme', initial)
    setTheme(initial)
  }, [theme, setTheme])

  const value = {
    theme: theme || 'light',
    setTheme,
    themes: THEMES,
  }

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

export function useTheme() {
  return useContext(ThemeContext)
}