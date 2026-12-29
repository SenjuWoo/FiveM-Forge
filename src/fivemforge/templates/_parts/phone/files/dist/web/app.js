// Only for NPWD. That phone shows no pages: it runs this file and puts the component it finds under this name into its screen.
// The component is a frame with the page of the app, so there is nothing to build. The name and the place of this file are NPWD's rules.
(() => {
  const name = document.currentScript?.src.match(/cfx-nui-([^/]+)/)?.[1] ?? "{{name}}";
  const at = `https://cfx-nui-${name}/web`;
  const make = window.__npwd_React.createElement;
  window[`__npwd_ext_${name.replace(/[^a-z0-9]/gi, "_")}`] = {
    default: () => make("iframe", { src: `${at}/index.html`, title: name, allow: "autoplay", style: { display: "block", width: "100%", height: "100%", border: 0 } }),
    icon: ({ className }) => make("img", { src: `${at}/icon.svg`, alt: "", className, style: { width: "100%", height: "100%", borderRadius: "inherit" } }),
  };
})();
