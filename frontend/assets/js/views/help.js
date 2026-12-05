import { html, mount } from "../core/dom.js";
import { session } from "../core/store.js";
import { roleLabel } from "../core/format.js";
import { pageHead } from "../components/states.js";

export default function help(root) {
  root.classList.add("narrow");
  const role = session.user.role;
  const section = (id, title, body) => html`<section class="vx-panel vx-panel-pad" id="${id}" aria-labelledby="${id}-h">
    <h2 class="section-title" id="${id}-h">${title}</h2><div class="vx-stack mt-3">${body}</div></section>`;
  mount(root, html`${pageHead({ eyebrow: "Help", title: "Using Virelix", lede: "How search, your workspace and external AI processing work." })}
  <div class="vx-stack-lg">
    ${section("search", "How search works", html`
      <p>Virelix splits queries and documents into words using the same spelling and punctuation rules. Ordinary searches skip common wording, so “What is an inverted index?” searches for <span class="mono">inverted index</span>. Use double quotes or Exact phrase to keep every word in a phrase.</p>
      <p>Results are <strong>ranked by term frequency</strong>. A document's <strong>score</strong> is the total number of times your words occur in its title and text. For example, a document that mentions “python” three times and “programming” twice scores 5 for <span class="mono">python programming</span>. Typing a word twice doesn't count it twice. Documents with equal scores are listed by title.</p>
      <p>A score is a count, not a percentage or a measure of confidence. Each result shows its score and the count for every word, for example <span class="mono">python ×3</span>, and the passage where your words appear, highlighted. When the words only occur in the title, the document's opening is shown instead.</p>
      <dl class="vx-ledger"><div><dt>Any term</dt><dd>At least one search term must appear. If you use quotes, each quoted phrase is required and other search terms can add to the score.</dd></div>
        <div><dt>All terms</dt><dd>Every search term and every quoted phrase must appear somewhere in the document.</dd></div>
        <div><dt>Exact phrase</dt><dd>The words must appear next to each other, in order.</dd></div></dl>
      <p>Sorting by title or date reorders the complete result set, not just the current page. Filters by source and subject apply before ranking.</p>`)}
    ${section("overview", "The AI Overview tab", html`<p>Document excerpts quote up to three sentences from the shared corpus and can be saved. With Virelix AI enabled, you can request a generated overview with citations to the passages it used.</p>`)}
    ${section("categories", "Search categories", html`<p>All searches the local index. Web finds public sources and can synthesize a cited answer. Code searches public repositories. Images returns files with source and credit information. Your query goes to an external service when you choose one of these search actions.</p>`)}
    ${section("files", "Private attachments", html`<p>Attach <span class="mono">.txt</span> files from the home page or <a href="/files">Your files</a>. Only you can see them. They're included in your searches when “My attachments” is selected, deleted automatically after 24 hours, and never added to the shared corpus. PDF, Word and image files aren't supported.</p>`)}
    ${section("workspace", "History, saved results and collections", html`<p><a href="/history">Search history</a> records each search you submit. You can turn it off under <a href="/settings/privacy">Privacy &amp; security</a>. <a href="/saved">Saved results</a> keeps documents and excerpts. <a href="/collections">Collections</a> group documents into named lists. All three are private to your account, including from administrators.</p>`)}
    ${section("roles", "Account roles", html`<dl class="vx-ledger">
        <div><dt>Member</dt><dd>Search, save, collect and attach private files. Every new account starts here.</dd></div>
        <div><dt>Admin</dt><dd>Everything a member can do, plus managing the shared corpus, the document index and member accounts. Granted only by invitation from the Owner.</dd></div>
        <div><dt>Owner</dt><dd>One account per installation, set by the server administrator. Invites and removes Admins.</dd></div></dl>
      <p class="meta">You're signed in as ${role === "admin" || role === "owner" ? "an" : "a"} <strong>${roleLabel(role)}</strong>.</p>`)}
    ${section("ai", "AI and voice privacy", html`<p>Virelix AI uses an external service to process your question and relevant evidence. Before each private-file request, you choose the files and confirm that relevant excerpts may be shared. Voice search sends the recording to an external transcription service after you agree to record. You can edit the transcript before searching.</p>
      <p>Ordinary document search runs locally. <a href="https://console.groq.com/docs/your-data" target="_blank" rel="noopener noreferrer">External AI service data policy</a>.</p>`)}
    ${section("keys", "Keyboard", html`<dl class="vx-ledger"><div><dt><kbd>/</kbd></dt><dd>Focus the search field</dd></div>
      <div><dt><kbd>Esc</kbd></dt><dd>Clear the search field, or close the filter panel, menus and dialogs</dd></div>
      <div><dt><kbd>←</kbd> <kbd>→</kbd></dt><dd>Move between search category tabs</dd></div></dl>`)}
  </div>`);
}
