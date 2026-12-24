import { createBrowserRouter } from "react-router";
import { ErrorPage, Layout } from "./components/layout";
import { Home } from "./pages/home";

/** Each page is loaded when it is opened, so the first visit stays small on a slow mobile connection. */
export const routes = [
  {
    path: "/",
    Component: Layout,
    ErrorBoundary: ErrorPage,
    children: [
      { index: true, Component: Home },
      {
        path: "products/:code",
        lazy: async () => ({ Component: (await import("./pages/product")).ProductPage }),
      },
      { path: "origin", lazy: async () => ({ Component: (await import("./pages/origin")).OriginPage }) },
      {
        path: "landed-cost",
        lazy: async () => ({ Component: (await import("./pages/landed-cost")).LandedCostPage }),
      },
      {
        path: "opportunities",
        lazy: async () => ({ Component: (await import("./pages/markets")).MarketsPage }),
      },
      {
        path: "assistant",
        lazy: async () => ({ Component: (await import("./pages/assistant")).AssistantPage }),
      },
      { path: "sign-in", lazy: async () => ({ Component: (await import("./pages/sign-in")).SignInPage }) },
      {
        path: "my",
        lazy: async () => ({ Component: (await import("./pages/mine")).MineLayout }),
        children: [
          { path: "products", lazy: async () => ({ Component: (await import("./pages/mine")).MyProducts }) },
          {
            path: "documents",
            lazy: async () => ({ Component: (await import("./pages/documents")).Documents }),
          },
          {
            path: "documents/:id",
            lazy: async () => ({ Component: (await import("./pages/documents")).Document }),
          },
          { path: "plans", lazy: async () => ({ Component: (await import("./pages/plans")).Plans }) },
          { path: "plans/:id", lazy: async () => ({ Component: (await import("./pages/plans")).PlanPage }) },
          { path: "profile", lazy: async () => ({ Component: (await import("./pages/profile")).Profile }) },
        ],
      },
      { path: "*", Component: ErrorPage },
    ],
  },
];

export const router = createBrowserRouter(routes);
