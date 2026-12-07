/**
 * Notices in the status colours of the "Atlas" scheme. The meaning is always carried by a symbol and
 * a text; colour only supports it (a coloured edge), and text stays in the text colours.
 */
import type { CSSProperties, ReactNode } from "react";

type Kind = "info" | "warn" | "error" | "neutral";
const KIND: Record<string, Kind> = { orange: "warn", red: "error", gray: "neutral", atlas: "info" };
const EDGE: Record<Kind, string> = {
  info: "var(--sa-primary)",
  warn: "var(--sa-warn)",
  error: "var(--sa-error)",
  neutral: "var(--sa-off)",
};
const BG: Record<Kind, string> = {
  info: "var(--sa-primary-bg)",
  warn: "var(--sa-accent-bg)",
  error: "var(--sa-surface)",
  neutral: "var(--sa-surface)",
};

interface Props {
  /** Kept compatible with the old colour names: orange = warning, red = error, gray = neutral, atlas = info. */
  color?: string;
  title?: ReactNode;
  children?: ReactNode;
  role?: string;
  style?: CSSProperties;
  mt?: string | number;
  "data-testid"?: string;
}

export function Notice({ color = "gray", title, children, role, style, mt, ...rest }: Props) {
  const kind = KIND[color] ?? "neutral";
  return (
    <div
      role={role}
      data-testid={rest["data-testid"]}
      data-kind={kind}
      style={{
        background: BG[kind],
        border: "1px solid var(--sa-border)",
        borderLeft: `4px solid ${EDGE[kind]}`,
        borderRadius: 6,
        padding: "10px 14px",
        color: "var(--sa-text)",
        marginTop: mt === undefined ? undefined : typeof mt === "number" ? mt : 8,
        ...style,
      }}
    >
      {title && <div style={{ fontWeight: 600, fontSize: 14 }}>{title}</div>}
      {children && <div style={{ fontSize: 14, marginTop: title ? 4 : 0 }}>{children}</div>}
    </div>
  );
}
