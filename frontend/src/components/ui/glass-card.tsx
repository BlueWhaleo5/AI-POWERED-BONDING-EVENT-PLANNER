import * as React from "react"
import { cn } from "@/lib/utils"

export interface GlassCardProps extends React.HTMLAttributes<HTMLDivElement> {
  hoverEffect?: boolean;
}

const GlassCard = React.forwardRef<HTMLDivElement, GlassCardProps>(
  ({ className, hoverEffect = false, ...props }, ref) => {
    return (
      <div
        ref={ref}
        className={cn(
          "glass-panel rounded-3xl p-6 relative overflow-hidden transition-all duration-300",
          hoverEffect && "hover:shadow-3xl hover:border-white/30 hover:-translate-y-1",
          className
        )}
        {...props}
      >
        {/* Subtle inner highlight */}
        <div className="absolute inset-0 bg-gradient-to-br from-white/10 to-transparent opacity-0 pointer-events-none group-hover:opacity-100 transition-opacity" />
        {props.children}
      </div>
    )
  }
)
GlassCard.displayName = "GlassCard"

export { GlassCard }
