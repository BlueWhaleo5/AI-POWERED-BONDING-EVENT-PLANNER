"use client";

import { useEffect, useState, type ReactNode } from "react";
import { I18nextProvider } from "react-i18next";
import i18n, { LOCALE_STORAGE_KEY, type Locale } from "./config";

export function useLocale() {
  const [locale, setLocaleState] = useState<Locale>(i18n.language as Locale);

  useEffect(() => {
    const onChange = (lng: string) => setLocaleState(lng as Locale);
    i18n.on("languageChanged", onChange);
    return () => { i18n.off("languageChanged", onChange); };
  }, []);

  const setLocale = (next: Locale) => {
    i18n.changeLanguage(next);
    window.localStorage.setItem(LOCALE_STORAGE_KEY, next);
    document.documentElement.lang = next;
  };

  return { locale, setLocale };
}

export function I18nProvider({ children }: { children: ReactNode }) {
  useEffect(() => {
    document.documentElement.lang = i18n.language;
  }, []);

  return <I18nextProvider i18n={i18n}>{children}</I18nextProvider>;
}
