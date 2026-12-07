/**
 * Accessible data table: real <table>, sortable by header buttons, optional search, its own
 * scroll container that can be focused and scrolled with the keyboard.
 */
import { Group, Text, TextInput } from "@mantine/core";
import { useMemo, useState, type ReactNode } from "react";
import { t } from "../../i18n/bg";
import { fmtInt } from "../../lib/format";

export interface Column<R> {
  key: string;
  header: string;
  numeric?: boolean;
  render: (row: R) => ReactNode;
  /** Value used for sorting; omit to make the column unsortable. */
  sort?: (row: R) => number | string | null;
  help?: string;
}

interface Props<R> {
  caption: string;
  columns: Column<R>[];
  rows: R[];
  rowKey: (row: R) => string;
  /** Tie-breaker: the canonical code, so equal values are ordered the same in every view. */
  tieBreak?: (row: R) => string;
  initialSort?: { key: string; desc: boolean };
  searchText?: (row: R) => string;
  searchLabel?: string;
  selectedKey?: string | null;
  footer?: ReactNode;
  maxHeight?: number;
  testId?: string;
}

export function DataTable<R>({
  caption,
  columns,
  rows,
  rowKey,
  tieBreak,
  initialSort,
  searchText,
  searchLabel,
  selectedKey,
  footer,
  maxHeight = 520,
  testId,
}: Props<R>) {
  const [sort, setSort] = useState(initialSort ?? null);
  const [needle, setNeedle] = useState("");
  const visible = useMemo(() => {
    const q = needle.trim().toLocaleLowerCase("bg");
    let out = q && searchText ? rows.filter((r) => searchText(r).toLocaleLowerCase("bg").includes(q)) : rows.slice();
    const col = sort ? columns.find((c) => c.key === sort.key) : undefined;
    if (col?.sort && sort) {
      const dir = sort.desc ? -1 : 1;
      const tie = tieBreak ?? rowKey;
      out = out.sort((a, b) => {
        const va = col.sort!(a);
        const vb = col.sort!(b);
        let cmp: number;
        if (va === null && vb === null) cmp = 0;
        else if (va === null)
          return 1; // unknown values always last
        else if (vb === null) return -1;
        else if (typeof va === "number" && typeof vb === "number") cmp = va - vb;
        else cmp = String(va).localeCompare(String(vb), "bg");
        return cmp * dir || tie(a).localeCompare(tie(b));
      });
    }
    return out;
  }, [rows, needle, sort, columns, searchText, tieBreak, rowKey]);

  const toggle = (key: string, numeric?: boolean) =>
    setSort((cur) => (cur?.key === key ? { key, desc: !cur.desc } : { key, desc: !!numeric }));

  return (
    <div data-testid={testId}>
      {searchText && (
        <Group mb="xs" gap="sm" align="flex-end">
          <TextInput
            label={searchLabel ?? t.common.searchIn}
            value={needle}
            onChange={(e) => setNeedle(e.currentTarget.value)}
            size="xs"
            maxLength={80}
            w={260}
            type="search"
          />
          <Text size="xs" className="sa-secondary" role="status" aria-live="polite">
            {fmtInt(visible.length)} {t.common.rows}
          </Text>
        </Group>
      )}
      <div className="sa-table-scroll" style={{ maxHeight }} tabIndex={0} role="region" aria-label={caption}>
        <table>
          <caption
            style={{ captionSide: "top", textAlign: "left", padding: "6px 10px", fontSize: 13 }}
            className="sa-secondary"
          >
            {caption}
          </caption>
          <thead>
            <tr>
              {columns.map((c) => {
                const active = sort?.key === c.key;
                return (
                  <th
                    key={c.key}
                    scope="col"
                    className={c.numeric ? "num" : undefined}
                    aria-sort={active ? (sort!.desc ? "descending" : "ascending") : undefined}
                    title={c.help}
                  >
                    {c.sort ? (
                      <button type="button" className="sa-sort-button" onClick={() => toggle(c.key, c.numeric)}>
                        {c.header}
                        <span aria-hidden="true">{active ? (sort!.desc ? "▼" : "▲") : "↕"}</span>
                      </button>
                    ) : (
                      c.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {visible.map((row) => {
              const key = rowKey(row);
              return (
                <tr key={key} aria-selected={selectedKey === key ? true : undefined} data-row={key}>
                  {columns.map((c) => (
                    <td key={c.key} className={c.numeric ? "num" : undefined} data-col={c.key}>
                      {c.render(row)}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
          {footer && <tfoot>{footer}</tfoot>}
        </table>
      </div>
    </div>
  );
}
