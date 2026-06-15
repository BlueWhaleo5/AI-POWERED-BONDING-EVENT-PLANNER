import { useState, useEffect } from "react"

export function useToast() {
  const toast = ({ title, description, variant }: { title?: string, description?: string, variant?: "default" | "destructive" }) => {
    if (variant === "destructive") {
      alert(`[${title || "Lỗi"}] ${description}`)
    } else {
      alert(`[${title || "Thành công"}] ${description}`)
    }
  }
  
  return { toast }
}
