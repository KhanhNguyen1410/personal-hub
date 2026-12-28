import type { ComponentProps } from "react";

type Variant = "primary" | "outline" | "text" | "danger";

/** `type="button"` unless told otherwise: the browser's own default submits the form around it. */
export function Button({
  variant = "outline",
  type = "button",
  ...rest
}: Omit<ComponentProps<"button">, "className"> & { variant?: Variant }) {
  return <button type={type} className={`button button--${variant}`} {...rest} />;
}
