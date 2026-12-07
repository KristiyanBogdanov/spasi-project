import { lazy, Suspense, type ReactNode } from "react";
import { createBrowserRouter, type RouteObject } from "react-router-dom";
import { Loading } from "../components/states/States";
import { NotFoundPage } from "../pages/NotFound";
import { OverviewPage } from "../pages/Overview";
import { Layout } from "./Layout";

// pages other than the overview are loaded on demand, so the first screen does not wait for the map code
const AtlasPage = lazy(() => import("../pages/Atlas").then((m) => ({ default: m.AtlasPage })));
const HistoryPage = lazy(() => import("../pages/History").then((m) => ({ default: m.HistoryPage })));
const ComparePage = lazy(() => import("../pages/Compare").then((m) => ({ default: m.ComparePage })));
const CategoryListPage = lazy(() => import("../pages/CategoryList").then((m) => ({ default: m.CategoryListPage })));
const CategoryProfilePage = lazy(() =>
  import("../pages/CategoryProfile").then((m) => ({ default: m.CategoryProfilePage })),
);
const ClubsPage = lazy(() => import("../pages/Clubs").then((m) => ({ default: m.ClubsPage })));
const MethodologyPage = lazy(() => import("../pages/Methodology").then((m) => ({ default: m.MethodologyPage })));

const later = (node: ReactNode) => <Suspense fallback={<Loading />}>{node}</Suspense>;

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <Layout />,
    children: [
      { index: true, element: <OverviewPage /> },
      { path: "atlas", element: later(<AtlasPage />) },
      { path: "history", element: later(<HistoryPage />) },
      { path: "compare", element: later(<ComparePage />) },
      { path: "sports", element: later(<CategoryListPage kind="sport" />) },
      { path: "sports/:id", element: later(<CategoryProfilePage kind="sport" />) },
      { path: "federations", element: later(<CategoryListPage kind="federation" />) },
      { path: "federations/:id", element: later(<CategoryProfilePage kind="federation" />) },
      { path: "clubs", element: later(<ClubsPage />) },
      { path: "methodology", element: later(<MethodologyPage />) },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];

export const router = createBrowserRouter(routes);
