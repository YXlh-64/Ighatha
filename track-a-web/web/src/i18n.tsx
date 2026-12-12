import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import ar from './locales/ar.json'
import en from './locales/en.json'

export type Lang = 'ar' | 'en'
type Dict = Record<string, string>
const dicts: Record<Lang, Dict> = { ar, en }

interface I18n {
  lang: Lang
  t: (key: string, fallback?: string) => string
  setLang: (l: Lang) => void
  fmtTime: (iso?: string | null) => string
  fmtNum: (n: number | null | undefined) => string
}

const Ctx = createContext<I18n | null>(null)

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => (localStorage.getItem('lang') === 'en' ? 'en' : 'ar'))

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr'
    localStorage.setItem('lang', lang)
  }, [lang])

  const t = useCallback((key: string, fallback?: string) => dicts[lang][key] ?? en[key as keyof typeof en] ?? fallback ?? key, [lang])
  const fmtTime = useCallback(
    (iso?: string | null) => {
      if (!iso) return '—'
      // Latin digits keep times and IDs unambiguous in mixed-direction text.
      return new Intl.DateTimeFormat(lang === 'ar' ? 'ar-DZ-u-nu-latn' : 'en-GB', {
        dateStyle: 'short',
        timeStyle: 'short',
        hourCycle: 'h23',
      }).format(new Date(iso)).replace(/\u200f/g, '')
    },
    [lang],
  )
  const fmtNum = useCallback((n: number | null | undefined) => (n === null || n === undefined ? '—' : String(n)), [])
  const value = useMemo(() => ({ lang, t, setLang: setLangState, fmtTime, fmtNum }), [lang, t, fmtTime, fmtNum])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useI18n(): I18n {
  const v = useContext(Ctx)
  if (!v) throw new Error('I18nProvider missing')
  return v
}
