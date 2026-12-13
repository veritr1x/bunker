  const grantRows = new Map(Array.from(document.querySelectorAll("form[data-grant]"), row => [row.dataset.id, row]));
  const formatCount = new Intl.NumberFormat({{ text_language()|tojson }}, {numberingSystem: "latn"});
  const ownedLabel = {{ t("pods.player.owned_count", owned="{owned}", total="{total}")|tojson }};
  const missingLabel = {{ t("pods.player.grant_missing", n="{n}")|tojson }};

  const searchInput = document.querySelector(".costume-search");
  const searchStyle = document.createElement("style");
  document.head.append(searchStyle);
  const lists = Array.from(document.querySelectorAll(".grant-list[data-group]"));
  const searchGroups = lists.map(list => ({
    selector: `.grant-list[data-group="${CSS.escape(list.dataset.group)}"] > .grant-rows`,
    text: Array.from(list.querySelectorAll("form[data-grant]"), row => row.dataset.name + "\n" + row.dataset.id).join("\n")
  }));
  searchInput.addEventListener("input", () => {
    if (searchInput.dataset.visualFilter) return;
    const query = searchInput.value.trim().toLowerCase();
    if (!query) {
      searchStyle.textContent = "";
      return;
    }
    const term = CSS.escape(query);
    const rows = ` > form:not([data-name*="${term}"], [data-id*="${term}"])`;
    // Hide a whole group with one layout change when none of its rows can match.
    const unmatched = searchGroups.map(group => group.selector + (group.text.includes(query) ? rows : "")).join(", ");
    // Collapse filtered rows while retaining their controls and layout objects.
    searchStyle.textContent = `
      @media screen {
        ${unmatched} {
          visibility: hidden;
          content-visibility: hidden;
          height: 0;
          min-height: 0;
          padding-block: 0;
          border-block: 0;
          overflow: clip;
        }
      }
      @media print { ${unmatched} { display: none; } }`;
  });

  if (CSS.supports("content-visibility", "auto")) {
    // Preserve each row's actual height while its offscreen controls are skipped.
    const rows = new ResizeObserver(entries => {
      for (const {target, contentRect} of entries) {
        if (!contentRect.height) continue;
        rows.unobserve(target);
        target.style.containIntrinsicBlockSize = "auto " + contentRect.height + "px";
        target.classList.add("gear-measured");
      }
    });
    const widths = new WeakMap();
    const listSizes = new ResizeObserver(entries => {
      for (const {target, contentRect} of entries) {
        if (widths.get(target) === contentRect.width) continue;
        widths.set(target, contentRect.width);
        // Controls and names can wrap when their list changes width.
        for (const row of target.querySelectorAll("form[data-grant]")) {
          row.classList.remove("gear-measured");
          rows.observe(row);
        }
      }
    });
    lists.forEach(list => listSizes.observe(list));
  }

  // A box beside Grant all missing can leave one group out (Dark Memory weapons).
  const optionalGroup = document.getElementById("grant-missing-optional");
  function refreshGrantCounts() {
    let totalOwned = 0, missing = 0;
    for (const list of document.querySelectorAll(".grant-list[data-group]")) {
      const total = list.querySelectorAll("form[data-grant]").length;
      const owned = list.querySelectorAll("form[data-grant].owned").length;
      list.previousElementSibling.querySelector(".group-stats").textContent = owned + "/" + total;
      totalOwned += owned;
      if (!optionalGroup || optionalGroup.checked || list.dataset.group !== optionalGroup.dataset.group) missing += total - owned;
    }
    document.querySelector("[data-catalog-count]").textContent = fmt(ownedLabel, {
      owned: formatCount.format(totalOwned), total: formatCount.format(grantRows.size)
    });
    const button = document.getElementById("grant-missing-btn");
    if (button.dataset.busy !== "1") {
      button.disabled = button.dataset.reviewLabel ? totalOwned === grantRows.size : missing === 0;
      button.textContent = button.dataset.reviewLabel || fmt(missingLabel, {n: formatCount.format(missing)});
    }
  }

  function applyResults(results) {
    let added = 0;
    for (const result of results) {
      const form = grantRows.get(String(result.{{ result_key }}));
      if (!form || form.classList.contains("owned")) continue;
      const badge = form.querySelector("[data-current] .status-pill");
      badge.classList.replace("offline", "online");
      badge.textContent = MSG.owned;
      const checkbox = form.querySelector("[data-amount]");
      checkbox.checked = false;
      checkbox.disabled = true;
      form.querySelector("button[type=submit]").disabled = true;
      form.classList.add("grant-success", "owned");
      added++;
    }
    refreshGrantCounts();
    return added;
  }
  if (optionalGroup) optionalGroup.addEventListener("change", refreshGrantCounts);
