import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/**
 * Trả về tên venue theo ngôn ngữ hiện tại — dùng name_en khi locale là "en"
 * và venue có name_en, ngược lại fallback về name gốc (tiếng Việt).
 */
export function getVenueName(venue: { name?: string; name_en?: string | null } | null | undefined, locale: string): string {
  if (!venue) return ""
  if (locale === "en" && venue.name_en) return venue.name_en
  return venue.name || ""
}
