import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// kit/look.css stays outside of the build, so that `fivemforge ui wear <look>` changes the look without one.
const look: Plugin = {
  name: "look",
  transformIndexHtml: {
    order: "post",
    handler: (_, { server }) => ["fonts", "kit", "look"].map((name) => ({ tag: "link", attrs: { rel: "stylesheet", href: `${server ? "/" : "../"}kit/${name}.css` }, injectTo: "head-prepend" })),
  },
};

export default defineConfig({
  base: "./", // the page is https://cfx-nui-{{name}}/web/built/index.html, so "/assets" would miss
  publicDir: false,
  plugins: [react(), look],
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
