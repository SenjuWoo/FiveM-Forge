import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  base: "./", // the page is https://cfx-nui-{{name}}/web/built/index.html, so "/assets" would miss
  publicDir: false,
  plugins: [react()],
  server: { fs: { allow: [".."] } }, // `npm run dev` reads locales/ and tests/ui/
  build: {
    outDir: "built",
    target: "chrome103", // FiveM for GTA V Enhanced; Legacy has 144
    assetsInlineLimit: 0,
    modulePreload: false,
    license: { fileName: "licenses.md" },
    rolldownOptions: {
      output: { entryFileNames: "assets/[name].js", chunkFileNames: "assets/[name].js", assetFileNames: "assets/[name][extname]" },
    },
  },
});
