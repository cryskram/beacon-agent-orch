// Shared top nav. Include with <script src="/nav.js" defer></script> and a <nav class="top"></nav>.
const PAGES = [["/", "Dashboard"], ["/incidents.html", "Incidents"], ["/status.html", "Status page"], ["/settings.html", "Settings"], ["/agents.html", "Who built what"]];
document.addEventListener("DOMContentLoaded", () => {
  const nav = document.querySelector("nav.top");
  if (!nav) return;
  const here = location.pathname.replace(/index\.html$/, "");
  nav.innerHTML = `<span class="brand">◉ Beacon</span>` +
    PAGES.map(([href, label]) => `<a href="${href}" class="${href === here ? "active" : ""}">${label}</a>`).join("");
});
