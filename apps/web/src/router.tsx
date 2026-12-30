import {
  createRootRoute,
  createRoute,
  createRouter,
  redirect,
} from "@tanstack/react-router";

import { ExportPage } from "./export/ExportPage";
import { Layout } from "./Layout";
import { PondPage } from "./ponds/PondPage";
import { ProfilePage } from "./profile/ProfilePage";

const rootRoute = createRootRoute({ component: Layout });

const routeTree = rootRoute.addChildren([
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/",
    beforeLoad: () => {
      // eslint-disable-next-line @typescript-eslint/only-throw-error -- how the router redirects
      throw redirect({ to: "/profile", replace: true });
    },
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/profile",
    component: ProfilePage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/export",
    component: ExportPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/ponds",
    component: PondPage,
  }),
]);

export const router = createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
