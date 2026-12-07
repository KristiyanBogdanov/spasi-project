import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { DimensionsOut } from "../api/types";
import { addObject, MAX_OBJECTS } from "../pages/Compare";
import { InvalidParams, Kpi, WarningList } from "./common/Common";
import { describeFilters, regionOptions } from "./filters/Filters";
import {
  BootstrapProgress,
  EmptyState,
  ErrorState,
  Loading,
  QueryBoundary,
  Unavailable,
  UnknownNote,
  ZeroState,
} from "./states/States";
import { DataTable } from "./tables/DataTable";

const wrap = (ui: ReactNode) =>
  render(
    <MantineProvider>
      <MemoryRouter>{ui}</MemoryRouter>
    </MantineProvider>,
  );

const dims = {
  districts: [
    { code: "TSA", name: "Алфа" },
    { code: "TSB", name: "Бета" },
  ],
  municipalities: [
    { code: "TSA01", name: "Алфаград", district_code: "TSA" },
    { code: "TSB01", name: "Бетаград", district_code: "TSB" },
  ],
  sports: [
    { id: "s901", name: "футбол", canonical_name: "футбол", comparability: "stable", present: true, unknown: false },
  ],
  federations: [
    {
      id: "901",
      name: "Тестова федерация",
      canonical_name: "Тестова федерация",
      sport_id: "s901",
      comparability: "stable",
      present: true,
      same_name_federation_ids: [],
    },
  ],
} as DimensionsOut["data"];

describe("six distinguishable states", () => {
  it("renders each state with its own text and marker", () => {
    wrap(
      <>
        <Loading />
        <EmptyState />
        <ZeroState />
        <UnknownNote records={3} />
        <ErrorState error={new ApiError(500, "internal_error", "x")} onRetry={() => {}} />
        <Unavailable>изключено</Unavailable>
      </>,
    );
    const ids = ["state-loading", "state-empty", "state-zero", "state-unknown", "state-error", "state-unavailable"];
    const texts = ids.map((id) => screen.getByTestId(id).textContent);
    expect(new Set(texts).size).toBe(6);
    expect(screen.getByTestId("state-zero")).toHaveTextContent("действителна нула");
    expect(screen.getByTestId("state-unknown")).toHaveTextContent("3 вписвания са без установена община");
    expect(screen.getByTestId("state-loading")).toHaveAttribute("aria-busy", "true");
    expect(screen.getByTestId("state-error")).toHaveAttribute("role", "alert");
  });

  it("offers a retry on error and calls it", async () => {
    const retry = vi.fn();
    wrap(<ErrorState error={new ApiError(0, "network_error", "x")} onRetry={retry} />);
    expect(screen.getByTestId("state-error")).toHaveTextContent("Няма връзка със сървъра");
    await userEvent.click(screen.getByRole("button", { name: "Опитай отново" }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("never shows an old result as the new one: stale data is dimmed and announced", () => {
    const base = { error: null, isLoading: false, refetch: () => {} };
    const { rerender } = wrap(
      <QueryBoundary query={{ ...base, data: { n: 1 }, isPlaceholderData: false }}>
        {(d) => <span>стойност {d.n}</span>}
      </QueryBoundary>,
    );
    expect(screen.queryByTestId("state-stale")).toBeNull();
    rerender(
      <MantineProvider>
        <QueryBoundary query={{ ...base, data: { n: 1 }, isPlaceholderData: true }}>
          {(d) => <span>стойност {d.n}</span>}
        </QueryBoundary>
      </MantineProvider>,
    );
    expect(screen.getByTestId("state-stale")).toHaveTextContent("от предишния избор");
    expect(screen.getByText("стойност 1").parentElement).toHaveClass("sa-stale");
  });

  it("shows loading first and an error instead of data when the request failed", () => {
    const { rerender } = wrap(
      <QueryBoundary query={{ data: undefined, error: null, isLoading: true, refetch: () => {} }}>
        {() => <span>данни</span>}
      </QueryBoundary>,
    );
    expect(screen.getByTestId("state-loading")).toBeInTheDocument();
    rerender(
      <MantineProvider>
        <QueryBoundary
          query={{
            data: undefined,
            error: new ApiError(503, "no_published_data", "x"),
            isLoading: false,
            refetch: () => {},
          }}
        >
          {() => <span>данни</span>}
        </QueryBoundary>
      </MantineProvider>,
    );
    expect(screen.getByTestId("state-error")).toHaveTextContent("Все още няма публикувани данни");
    expect(screen.queryByText("данни")).toBeNull();
  });

  it("shows the progress of the initial load", () => {
    wrap(
      <BootstrapProgress
        caps={{
          catalog: false,
          scheduler: "disabled",
          data_mode: null,
          current_revision: null,
          api_version: "1",
          methodology_version: "1",
          bootstrap: {
            state: "running",
            step: "registry",
            step_no: 4,
            steps_total: 9,
            message: "downloaded 37/60 resources",
            progress: { done: 37, total: 60 },
          },
        }}
      />,
    );
    const box = screen.getByTestId("bootstrap-progress");
    expect(box).toHaveTextContent("Стъпка 4 от 9");
    expect(box).toHaveTextContent("Изтегляне на версиите на регистъра");
    expect(box).toHaveTextContent("37 от 60");
  });
});

describe("filters and notices", () => {
  it("describes the applied filters in words", () => {
    expect(describeFilters(dims, {})).toBe("без филтри");
    expect(
      describeFilters(dims, { sports: ["s901"], federations: ["901"], region: "TSA01", level: "municipality" }),
    ).toBe("Спортни категории: футбол · Федерации: Тестова федерация · община: Алфаград");
    expect(regionOptions(dims, "municipality", "TSB")).toEqual([{ value: "TSB01", label: "Бетаград (област Бета)" }]);
    expect(regionOptions(dims, "district")).toHaveLength(2);
  });

  it("tells which parameters were ignored", () => {
    wrap(<InvalidParams names={["sport", "sport", "level"]} />);
    expect(screen.getByTestId("invalid-params")).toHaveTextContent(
      "Параметрите „sport“, „level“ бяха невалидни и са пренебрегнати.",
    );
  });

  it("renders nothing when every parameter is valid", () => {
    wrap(<InvalidParams names={[]} />);
    expect(screen.queryByTestId("invalid-params")).toBeNull();
  });

  it("translates warnings by code and hides the ones shown as banners", () => {
    wrap(
      <WarningList
        warnings={[
          { code: "gap_in_range", message: "x" },
          { code: "fixture_data", message: "y" },
        ]}
      />,
    );
    expect(screen.getByTestId("warnings")).toHaveTextContent("Линията е прекъсната там");
    expect(screen.getByTestId("warnings")).not.toHaveTextContent("синтетични");
  });

  it("gives every KPI a definition that is reachable by keyboard", () => {
    wrap(<Kpi label="Вписвания" value="4 487" help="Едно вписване = клуб към една федерация." />);
    expect(screen.getByRole("button", { name: /Вписвания: Едно вписване/ })).toBeInTheDocument();
  });
});

describe("comparison limit", () => {
  it("refuses a sixth object and keeps the five selected ones", () => {
    const five = ["a", "b", "c", "d", "e"];
    expect(MAX_OBJECTS).toBe(5);
    expect(addObject(five.slice(0, 4), five)).toEqual({ ids: five, refused: false });
    expect(addObject(five, [...five, "f"])).toEqual({ ids: five, refused: true });
    expect(addObject(five, five.slice(0, 2))).toEqual({ ids: ["a", "b"], refused: false });
  });
});

describe("DataTable", () => {
  const rows = [
    { code: "B", name: "Бета", value: 5 },
    { code: "A", name: "Алфа", value: 5 },
    { code: "C", name: "Гама", value: 9 },
  ];
  const columns = [
    {
      key: "name",
      header: "Име",
      render: (r: (typeof rows)[number]) => r.name,
      sort: (r: (typeof rows)[number]) => r.name,
    },
    {
      key: "value",
      header: "Стойност",
      numeric: true,
      render: (r: (typeof rows)[number]) => String(r.value),
      sort: (r: (typeof rows)[number]) => r.value,
    },
  ];

  it("sorts by value and breaks ties by the code, the same way everywhere", async () => {
    wrap(
      <DataTable
        caption="Тест"
        rows={rows}
        columns={columns}
        rowKey={(r) => r.code}
        tieBreak={(r) => r.code}
        initialSort={{ key: "value", desc: true }}
        searchText={(r) => r.name}
      />,
    );
    const order = () => [...document.querySelectorAll("tbody tr")].map((tr) => tr.getAttribute("data-row"));
    expect(order()).toEqual(["C", "A", "B"]);
    await userEvent.click(screen.getByRole("button", { name: /Стойност/ }));
    expect(order()).toEqual(["A", "B", "C"]);
    expect(screen.getByRole("columnheader", { name: /Стойност/ })).toHaveAttribute("aria-sort", "ascending");
    await userEvent.type(screen.getByRole("searchbox"), "гам");
    expect(order()).toEqual(["C"]);
  });

  it("is a labelled, focusable scroll region with a real table", () => {
    wrap(<DataTable caption="Достъпна таблица" rows={rows} columns={columns} rowKey={(r) => r.code} />);
    const region = screen.getByRole("region", { name: "Достъпна таблица" });
    expect(region).toHaveAttribute("tabindex", "0");
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getAllByRole("columnheader")).toHaveLength(2);
  });
});
