// Starts the web app. Cesium's styles come first, so that ours can override them.
import "cesium/Build/Cesium/Widgets/widgets.css";
import "./styles.css";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { router } from "./router";

const root = document.getElementById("root");
if (!root) throw new Error("Missing #root element");

// Caches what the API returns, so pages can share it, such as the list of datasets.
const queryClient = new QueryClient();

// While developing, StrictMode mounts every component twice, to show effects that don't clean up.
createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
