import { html } from "../core/dom.js";
import { modeLabel, num } from "../core/format.js";
import { icon } from "../core/icons.js";

function halftone() {
  const dots = [];
  for (let row = 0; row < 14; row++) {
    for (let col = 0; col < 22; col++) {
      const x = col / 21, y = row / 13;
      const fade = Math.max(0, 1 - Math.hypot((x - .76) * 1.18, (y - .21) * 1.7));
      if (fade < .07 || (x < .42 && y > .35)) continue;
      const radius = (.28 + fade * .93) * (.75 + .25 * Math.cos(col * .67 + row * .48));
      dots.push(html`<circle cx="${col * 7 + 2}" cy="${row * 7 + 2}" r="${radius.toFixed(2)}"/>`);
    }
  }
  return html`<svg class="vx-rank-art" viewBox="0 0 150 96" aria-hidden="true">${dots}</svg>`;
}

const art = halftone();
const SHORT_MODES = { any: "Any", all: "All", phrase: "Exact" };

export function retrievalPanel(data, { showTerms }) {
  const first = data.results[0];
  const score = first?.score;
  const terms = Object.entries(first?.term_frequencies ?? {});
  const hasContribution = Number.isFinite(score) && score > 0 && terms.length > 0
    && terms.every(([, count]) => Number.isInteger(count) && count >= 0)
    && terms.reduce((sum, [, count]) => sum + count, 0) === score;
  const latency = Number.isFinite(data.response_time_ms) ? num(data.response_time_ms) : "—";
  const stats = [
    [num(data.total), "Matched documents"],
    [num(data.terms.length), "Scoring terms"],
    [SHORT_MODES[data.mode] ?? "—", "Mode", modeLabel(data.mode)],
    [latency, "Time (ms)"],
  ];

  return html`<aside class="vx-rank" aria-labelledby="vx-rank-title">
    <div class="vx-rank-head">${art}
      <div class="eyebrow">Retrieval</div>
      <h2 id="vx-rank-title">How<br>results rank</h2>
    </div>
    <p class="vx-rank-description">Each document’s score is the sum of its matching term occurrences.</p>
    <dl class="vx-rank-stats">${stats.map(([value, label, title]) => html`
      <div><dt>${label}</dt><dd title="${title ?? value}">${value}</dd></div>`)}</dl>
    <section class="vx-contributions" aria-labelledby="vx-contribution-title">
      <h3 id="vx-contribution-title">Term contribution to score</h3>
      ${!showTerms ? html`<p class="meta">Term details are hidden in your search preferences.</p>`
        : hasContribution ? html`
        <p class="meta">First result on this page<br><strong data-contribution-title>${first.title}</strong> · score <span class="mono" data-contribution-score>${num(score)}</span></p>
        <ul>${terms.map(([term, count]) => {
          const percent = count / score * 100;
          const shown = `${Number(percent.toFixed(1))}%`;
          return html`<li class="vx-contribution">
            <span title="${term} ×${count}">${term}</span>
            <meter min="0" max="100" value="${percent}" aria-label="${term} contribution to score" aria-valuetext="${shown}"></meter>
            <span class="mono">${shown}</span>
          </li>`;
        })}</ul>` : html`<p class="meta">Term contributions are unavailable for this result set.</p>`}
    </section>
    <button type="button" class="vx-btn sm quiet vx-method" data-method>${icon("info", "sm")} How results are ranked</button>
    <a href="/help#search" class="vx-method-link">Search methodology ${icon("arrowUpRight", "sm")}</a>
  </aside>`;
}
