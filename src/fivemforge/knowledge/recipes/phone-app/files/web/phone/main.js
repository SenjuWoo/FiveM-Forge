// The page inside a phone. It lies in a frame of another resource, so the name of this one comes from the address.
// @ts-check
import { draw } from "./app.js";

const resource = location.hostname.replace(/^cfx-nui-/, "");

/** @param {string} name @param {unknown} data */
async function post(name, data) {
  try {
    const response = await fetch(`https://${resource}/${name}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
      signal: AbortSignal.timeout(10_000),
    });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

draw(document.body, post);
