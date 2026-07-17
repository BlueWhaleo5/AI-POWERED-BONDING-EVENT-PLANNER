"use client"

import { useLocale } from "@/lib/i18n/I18nProvider"

export function LanguageSwitcher() {
  const { locale, setLocale } = useLocale()

  return (
    <button
      onClick={() => setLocale(locale === "vi" ? "en" : "vi")}
      className="inline-flex items-center justify-center whitespace-nowrap text-xs font-bold transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring hover:bg-accent hover:text-accent-foreground h-10 w-10 rounded-full"
      title={locale === "vi" ? "Switch to English" : "Chuyển sang Tiếng Việt"}
      aria-label="Toggle language"
    >
      {locale === "vi" ? "EN" : "VI"}
    </button>
  )
}
