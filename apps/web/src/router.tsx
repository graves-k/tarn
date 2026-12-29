import {
  createRootRoute,
  createRoute,
  createRouter,
} from "@tanstack/react-router";

import { HomePage } from "./HomePage";
import { Layout } from "./Layout";
import { ProfilePage } from "./profile/ProfilePage";

const rootRoute = createRootRoute({ component: Layout });

const routeTree = rootRoute.addChildren([
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/",
    component: HomePage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/profile",
    component: ProfilePage,
  }),
]);

export const router = createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
