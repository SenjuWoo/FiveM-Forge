import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../base.css";
import "../{{kind}}.css";
import { start } from "../nui.js";
import { App } from "./{{kind}}";

if (import.meta.env.DEV) await import("./dev");

//@if kind=panel,tablet
const { languages = [] } = (await start()) ?? {};
//@else
await start();
//@end
createRoot(document.getElementById("app")!).render(
  <StrictMode>
//@if kind=panel,tablet
    <App languages={languages} />
//@else
    <App />
//@end
  </StrictMode>,
);
