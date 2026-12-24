import { createBrowserRouter, type LoaderFunctionArgs, redirect } from "react-router";
import { ErrorPage, Layout } from "./components/layout";
import { AssistantPage } from "./pages/assistant";
import { toolRoutes } from "./routes";

/** The assistant had its own address before it became the start page. */
function toStart({ request }: LoaderFunctionArgs) {
  return redirect(`/${new URL(request.url).search}`);
}

export const routes = [
  {
    path: "/",
    Component: Layout,
    ErrorBoundary: ErrorPage,
    children: [
      { index: true, Component: AssistantPage },
      { path: "assistant", loader: toStart },
      ...toolRoutes,
      { path: "sign-in", lazy: async () => ({ Component: (await import("./pages/sign-in")).SignInPage }) },
      { path: "*", Component: ErrorPage },
    ],
  },
];

export const router = createBrowserRouter(routes);
