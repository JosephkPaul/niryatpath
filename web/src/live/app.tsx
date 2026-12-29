/** The pages of the live version. "vite build --mode live" takes this file instead of src/app.tsx. */

import { createBrowserRouter } from "react-router";
import { ErrorPage } from "~/components/layout";
import { FilesPage } from "~/files/page";
import { PrivacyPage } from "~/files/privacy";
import { toolRoutes } from "~/routes";
import { LiveLayout, ToolsLayout } from "./layout";

export const routes = [
  {
    path: "/",
    Component: LiveLayout,
    ErrorBoundary: ErrorPage,
    children: [
      { index: true, Component: FilesPage },
      { path: "account", lazy: async () => ({ Component: (await import("~/files/account")).AccountPage }) },
      { path: "privacy", Component: PrivacyPage },
      {
        path: "services",
        lazy: async () => ({ Component: (await import("~/files/services-page")).ServicesPage }),
      },
      {
        Component: ToolsLayout,
        children: [
          {
            path: "assistant",
            lazy: async () => ({ Component: (await import("~/pages/assistant")).AssistantPage }),
          },
          ...toolRoutes,
        ],
      },
      { path: "*", Component: ErrorPage },
    ],
  },
];

export const router = createBrowserRouter(routes);
