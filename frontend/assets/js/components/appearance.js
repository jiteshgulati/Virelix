import { html, mount, $, on } from "../core/dom.js";
import { applyPrefs, selectedTheme } from "../core/prefs.js";
import { icon } from "../core/icons.js";

const THEMES = [
  ["light", "Light theme", "sun"], ["dark", "Dark theme", "moon"],
  ["oled", "OLED theme", "oled"], ["system", "System theme", "monitor"],
];

export function themeRows() {
  return html`${THEMES.map(([value, label, glyph]) => html`
    <button type="button" class="dropdown-item vx-account-row" data-quick-theme="${value}" aria-pressed="false">
      ${icon(glyph, "sm")}<span>${label}</span><span class="vx-theme-selected">${icon("check", "sm")}</span>
    </button>`)}`;
}

export function selectThemeRow(root, theme) {
  for (const button of root.querySelectorAll("[data-quick-theme]")) {
    button.setAttribute("aria-pressed", String(button.dataset.quickTheme === theme));
  }
}

export function authAppearance() {
  return html`<div class="dropdown vx-auth-appearance" data-auth-appearance>
    <button type="button" class="vx-btn quiet icon" data-bs-toggle="dropdown" data-bs-auto-close="outside"
      aria-expanded="false" aria-controls="vx-auth-theme-menu" data-auth-theme></button>
    <div class="dropdown-menu dropdown-menu-end vx-account-menu vx-auth-theme-menu" id="vx-auth-theme-menu"
      role="group" aria-label="Appearance preferences">${themeRows()}</div>
  </div>`;
}

export function bindAuthAppearance(root) {
  const group = $("[data-auth-appearance]", root);
  const button = $("[data-auth-theme]", group);
  const render = () => {
    const theme = selectedTheme();
    const [, label, glyph] = THEMES.find(([value]) => value === theme) || THEMES[0];
    button.title = `Appearance · ${label}`;
    button.setAttribute("aria-label", `Appearance, ${label} selected`);
    mount(button, icon(glyph));
    selectThemeRow(group, theme);
  };
  render();
  const off = on(group, "click", "[data-quick-theme]", (event, row) => {
    applyPrefs({ theme: row.dataset.quickTheme });
    render();
  });
  return () => {
    off();
    const dropdown = window.bootstrap.Dropdown.getInstance(button);
    dropdown?.hide();
    dropdown?.dispose();
  };
}
