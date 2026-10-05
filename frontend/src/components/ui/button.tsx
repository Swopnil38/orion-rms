"use client";

import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";

import { cn } from "@/lib/cn";
import { useDensity } from "@/lib/density";

import { Spinner } from "./spinner";

/** Design System §4.1. */
export const buttonVariants = cva(
  [
    "inline-flex items-center justify-center gap-2 rounded-md font-semibold whitespace-nowrap select-none",
    "transition-colors duration-(--motion-fast) ease-out",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
    "disabled:cursor-not-allowed disabled:opacity-50",
  ],
  {
    variants: {
      variant: {
        primary: "bg-primary text-primary-fg shadow-1 hover:bg-primary-hover",
        secondary: "border border-border-strong bg-surface text-text shadow-1 hover:bg-surface-sunken",
        ghost: "bg-transparent text-text hover:bg-surface-sunken",
        danger: "bg-danger text-inverse hover:opacity-90",
        ai: "border border-ai bg-ai-bg text-ai hover:opacity-90",
      },
      size: {
        sm: "h-8 px-3 text-label",
        md: "h-10 px-4 text-body",
        lg: "h-14 px-6 text-body-touch",
        xl: "h-16 px-8 text-h3",
      },
      fullWidth: { true: "w-full" },
    },
    defaultVariants: { variant: "secondary", size: "md" },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>, Omit<VariantProps<typeof buttonVariants>, "size"> {
  size?: "sm" | "md" | "lg" | "xl";
  loading?: boolean;
  icon?: ReactNode;
  asChild?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant, size, fullWidth, loading = false, icon, asChild = false, disabled, children, type, ...props },
  ref,
) {
  const density = useDensity();
  const resolvedSize = size ?? (density === "touch" ? "lg" : "md");
  const classes = cn(buttonVariants({ variant, size: resolvedSize, fullWidth }), className);
  if (asChild) {
    return (
      <Slot ref={ref} className={classes} {...props}>
        {children}
      </Slot>
    );
  }
  return (
    <button
      ref={ref}
      type={type ?? "button"}
      className={classes}
      // Disabled while loading to prevent double-submit (Design System §4.1).
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {loading ? <Spinner /> : icon}
      {children}
    </button>
  );
});
