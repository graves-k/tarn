import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { viteStaticCopy } from "vite-plugin-static-copy";

// Cesium loads its workers and images at runtime, so they are served as plain files.
const cesiumBuild = "node_modules/cesium/Build/Cesium";

export default defineConfig({
  // The same .env file that Docker Compose reads.
  envDir: "../..",
  define: {
    CESIUM_BASE_URL: JSON.stringify("/cesium/"),
  },
  plugins: [
    react(),
    viteStaticCopy({
      targets: ["Assets", "ThirdParty", "Widgets", "Workers"].map((folder) => ({
        src: `${cesiumBuild}/${folder}`,
        dest: "cesium",
        rename: { stripBase: cesiumBuild.split("/").length },
      })),
    }),
  ],
  // The bundled libraries' licenses require their notices to be shipped with the site.
  build: { license: { fileName: "licenses.md" } },
  server: {
    proxy: { "/api": process.env.API_URL ?? "http://127.0.0.1:8000" },
  },
});
