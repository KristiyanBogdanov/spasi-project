import { createBrowserRouter, type RouteObject } from "react-router-dom";
import { AtlasPage } from "../pages/Atlas";
import { ClubsPage } from "../pages/Clubs";
import { ComparePage } from "../pages/Compare";
import { HistoryPage } from "../pages/History";
import { MethodologyPage } from "../pages/Methodology";
import { NotFoundPage } from "../pages/NotFound";
import { OverviewPage } from "../pages/Overview";
import { CategoryProfilePage } from "../pages/CategoryProfile";
import { CategoryListPage } from "../pages/CategoryList";
import { Layout } from "./Layout";

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <Layout />,
    children: [
      { index: true, element: <OverviewPage /> },
      { path: "atlas", element: <AtlasPage /> },
      { path: "history", element: <HistoryPage /> },
      { path: "compare", element: <ComparePage /> },
      { path: "sports", element: <CategoryListPage kind="sport" /> },
      { path: "sports/:id", element: <CategoryProfilePage kind="sport" /> },
      { path: "federations", element: <CategoryListPage kind="federation" /> },
      { path: "federations/:id", element: <CategoryProfilePage kind="federation" /> },
      { path: "clubs", element: <ClubsPage /> },
      { path: "methodology", element: <MethodologyPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];

export const router = createBrowserRouter(routes);
