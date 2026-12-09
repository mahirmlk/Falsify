import * as React from "react";
import { cn } from "@/lib/utils";

export type BadgeVariant =
  | "default"
  | "secondary"
  | "destructive"
  | "outline"
  | "success"
  | "warning"
  | "info";

const variants: Record<BadgeVariant, string> = {
  default: "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900",
  secondary:
    "bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-200",
  destructive: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300",
  outline:
    "border border-slate-300 text-slate-600 dark:border-slate-700 dark:text-slate-300",
  success:
    "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
  warning: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  info: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300",
};

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
}

export function Badge({ className, variant = "default", ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium",
        variants[variant],
        className,
      )}
      {...props}
    />
  );
}
