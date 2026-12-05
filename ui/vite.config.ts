import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { federation } from "@module-federation/vite";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  base: "/integrations/matrix/ui/",
  build: {
    target: "chrome89",
    // No index.html: the host is the only page
    rolldownOptions: { input: "src/remote.tsx" },
  },
  resolve: { tsconfigPaths: true },
  // Dev only: Traefik sends the host name of the deployment
  server: { allowedHosts: true },
  plugins: [
    federation({
      name: "matrix-integration",
      filename: "remoteEntry.js",
      exposes: { "./remote-ui": "./src/remote.tsx" },
      shared: {
        react: { singleton: true },
        "react-dom": { singleton: true },
      },
      dts: false,
    }),
    react(),
    tailwindcss(),
  ],
});
