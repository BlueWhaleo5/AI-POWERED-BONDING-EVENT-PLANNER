"use client";

import { useEffect, useState, type ReactNode } from "react";
import { I18nextProvider } from "react-i18next";
import i18n, { LOCALE_STORAGE_KEY, getStoredLocale, type Locale } from "./config";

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
    // Áp dụng locale đã lưu (nếu khác mặc định) sau khi hydrate xong.
    // Trì hoãn bằng setTimeout để nhường chỗ cho các Suspense boundary
    // (vd. trang dùng useSearchParams) hydrate xong bằng locale mặc định
    // trước — nếu đổi ngay trong effect này, những boundary hydrate trễ
    // hơn phần còn lại của cây sẽ bị lệch nội dung server/client.
    const apply = () => {
      const stored = getStoredLocale();
      if (stored && stored !== i18n.language) {
        i18n.changeLanguage(stored);
      }
      document.documentElement.lang = i18n.language;
    };
    // Delay switching the language so Suspense boundaries that hydrate on a
    // later tick (e.g. pages reading useSearchParams) still see the default
    // locale during their own hydration pass — otherwise they'd render the
    // stored locale while the server-sent HTML they're hydrating against
    // used the default, causing a hydration mismatch.
    const timer = setTimeout(apply, 100);
    return () => clearTimeout(timer);
  }, []);

  return <I18nextProvider i18n={i18n}>{children}</I18nextProvider>;
}
