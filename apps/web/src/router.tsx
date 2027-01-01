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
import { RoadPage } from "./roads/RoadPage";

// Every page renders inside the layout, which holds the header and the globe.
const rootRoute = createRootRoute({ component: Layout });

/** The pages and their addresses. */
const routeTree = rootRoute.addChildren([
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/",
    // The home page is the Ponds page. Replacing the address keeps the back button working.
    beforeLoad: () => {
      // eslint-disable-next-line @typescript-eslint/only-throw-error -- how the router redirects
      throw redirect({ to: "/ponds", replace: true });
    },
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/profile",
    component: ProfilePage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/mosaic",
    component: ExportPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/ponds",
    component: PondPage,
  }),
  createRoute({
    getParentRoute: () => rootRoute,
    path: "/roads",
    component: RoadPage,
  }),
]);

export const router = createRouter({ routeTree });

// Lets TypeScript check the addresses in links and redirects.
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
