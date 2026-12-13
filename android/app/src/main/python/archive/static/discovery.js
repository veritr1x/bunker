/* Results and filters stay regular, shareable Archive links. */
(() => {
  "use strict";
  const form = document.querySelector(".as-form");
  if (!form) return;
  const query = form.elements.q, select = form.elements.section;
  const submitted = query.defaultValue.trim();
  const scope = new URLSearchParams(location.search).get("section") || "";
  select.addEventListener("change", () => {
    if (query.value.trim() !== submitted) return;
    location.assign(select.selectedOptions[0].dataset.url);
  });
  for (const tab of document.querySelectorAll(".as-tabs a")) {
    tab.addEventListener("click", event => {
      if (query.value.trim() === submitted || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      select.value = new URL(tab.href).searchParams.get("section") || "";
      form.submit();
    });
  }
  addEventListener("pageshow", () => { select.value = scope; if (select.selectedIndex < 0) select.selectedIndex = 0; });

  if (!submitted) return;
  const term = submitted.slice(0, 200).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const literal = new RegExp(term, "iu");
  for (const el of document.querySelectorAll(".as-title strong, .as-title small")) {
    const text = el.textContent, match = literal.exec(text);
    if (!match) continue;
    const mark = document.createElement("mark");
    mark.textContent = match[0];
    el.replaceChildren(text.slice(0, match.index), mark, text.slice(match.index + match[0].length));
  }
})();
