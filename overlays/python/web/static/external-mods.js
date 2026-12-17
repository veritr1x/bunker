(() => {
  "use strict";
  const view = window.BunkerView;
  const $ = id => document.getElementById(id);
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  };
  const button = (text, action, cls) => {
    const el = node("button", text, cls);
    el.onclick = action;
    return el;
  };
  if (view) {
    const search = view.search($("find").placeholder);
    search.querySelector("input").id = "find";
    $("find").replaceWith(search);
    for (const el of $("external-mods").querySelectorAll("[data-icon]")) el.prepend(view.icon(el.dataset.icon));
    view.keyRows($("entries"), ".p-row", row => row.click());
  }
  function dialog(title, body, accept, action, cancel = "Cancel") {
    if (view) return view.dialog(title, body, {accept, onAccept:action, cancel});
    const dlg = node("dialog",null,"em-dialog");
    dlg.setAttribute("aria-label",title);
    const foot = node("div",null,"em-actions");
    foot.append(button(cancel,()=>dlg.close(),"secondary"));
    if (accept) {
      dlg.confirm = button(accept,()=>{ dlg.close(); action(); });
      foot.append(dlg.confirm);
    }
    dlg.append(node("h2",title),body,foot);
    dlg.onclose = () => dlg.remove();
    document.body.append(dlg);
    dlg.showModal();
    return dlg;
  }
  let saved, originals, mods, selected, busy = false;
  function load(data, focus) {
    saved = data;
    originals = new Map(data.mods.map(m => [m.id,m]));
    mods = JSON.parse(JSON.stringify(data.mods));
    selected = mods.find(m => m.id === focus) || mods[0];
    $("find").value = "";
    render();
  }
  function selection(list) {
    return list.map(({id, digest, enabled, values}) => ({id, digest, enabled, values}));
  }
  function warn(message) {
    $("message").textContent = message;
  }
  function edited(m) {
    const old = originals.get(m.id);
    return m.enabled !== old.enabled || Object.keys(m.options).some(key => m.values[key] !== old.values[key]);
  }
  function status() {
    const enabled = mods.filter(m => m.enabled);
    const issues = [];
    const owners = new Map();
    for (const [index, mod] of enabled.entries()) {
      for (const id of mod.requires)
        if (!enabled.slice(0, index).some(m => m.id === id)) issues.push("Load " + id + " before " + mod.name + ".");
      for (const id of mod.conflicts)
        if (enabled.some(m => m.id === id)) issues.push(mod.name + " conflicts with " + id + ".");
      for (const {label, when} of mod.claims || []) {
        if (when && !mod.values[when]) continue;
        const owner = owners.get(label);
        if (owner && owner.id !== mod.id) issues.push(owner.name + " and " + mod.name + " both control " + label + ".");
        owners.set(label,mod);
      }
    }
    const restore = saved.restore ? ["Game settings are out of sync. Apply to restore this selection."] : [];
    $("issues").replaceChildren(...[...saved.errors, ...restore, ...issues].map(text => node("div", text)));
    $("count").textContent = enabled.length + " of " + mods.length + " enabled";
    $("earlier").disabled = !selected || mods.indexOf(selected) === 0;
    $("later").disabled = !selected || mods.indexOf(selected) === mods.length - 1;
    $("disable").disabled = !enabled.length;
    const hasEdits = mods.some((m,i) => m.id !== saved.mods[i].id || edited(m));
    $("undo").disabled = !hasEdits;
    const dirty = saved.restore || hasEdits || mods.some(m => m.changed && m.enabled) ||
      saved.active.some(id => !mods.find(m => m.id === id));
    $("apply").disabled = !dirty || !!issues.length;
    warn(dirty ? "Unapplied changes" : "");
  }
  function entries() {
    const query = $("find").value.trim().toLowerCase();
    const matches = m => [m.name,m.author,m.id].join(" ").toLowerCase().includes(query);
    if (!selected || !matches(selected)) selected = mods.find(matches);
    const list = $("entries");
    list.replaceChildren();
    mods.forEach((m, i) => {
      if (!matches(m)) return;
      const row = node("div", null, "em-entry");
      row.classList.toggle("em-edited", edited(m));
      const pick = button(null, () => {
        selected = m;
        render();
        $("entries").querySelector("[aria-pressed=true]")?.focus({preventScroll:true});
      },"p-row");
      pick.title = m.name + " · " + m.author + " · v" + m.version;
      pick.setAttribute("aria-pressed", String(m === selected));
      const label = node("span");
      label.append(node("strong",m.name),node("small",m.author + " · v" + m.version));
      pick.append(node("span", String(i+1).padStart(2,"0"), "em-number"), label);
      const toggle = node("input");
      toggle.type = "checkbox";
      toggle.checked = m.enabled;
      toggle.setAttribute("aria-label","Enable " + m.name);
      toggle.onchange = () => {
        selected = m;
        m.enabled = toggle.checked;
        render();
        $("entries").querySelector("[aria-pressed=true] + input")?.focus({preventScroll:true});
      };
      row.append(pick,toggle);
      list.append(row);
    });
    if (!list.childElementCount) list.append(node("p",mods.length ? "No matching mods." : "Your library is empty."));
    const current = list.querySelector("[aria-pressed=true]");
    if (current && view) view.scrollActive(current,list);
  }
  function move(step) {
    const index = mods.indexOf(selected);
    mods.splice(index,1);
    mods.splice(index+step,0,selected);
    $("find").value = "";
    entries();
    status();
    $("entries").querySelector("[aria-pressed=true]").scrollIntoView({block:"nearest"});
  }
  function costumeName(id) {
    if (!id) return "Keep original";
    for (const [role, items] of saved.costumes.groups) {
      const item = items.find(row => row.id === id);
      if (item) return id < 0 || item.name === role ? item.name : role + " (" + item.name + ")";
    }
    return "ID " + id;
  }
  function storyHint(m) {
    const entries = m.menu.filter(entry => !entry.when || m.values[entry.when]);
    if (!entries.length) return "Turn on a story in Options to show its game entry.";
    const places = entries.map(entry => {
      const path = entry.slot === "subquests" ? "Quests → Subquests" :
        entry.slot === "menu" ? "Mama’s Menu" : "Quests → Subquests or Mama’s Menu";
      return path + " · " + entry.title;
    });
    const prefix = !m.enabled ? "Enable and apply to play. " :
      edited(m) || m.changed || !m.inGame.length ? "After applying, open " : "";
    return prefix + places.join("  /  ");
  }
  function field(m, key, def) {
    const row = node("label",null,"em-field");
    const name = node("span",def.label);
    if (def.help) name.append(node("small",def.help));
    const control = node(def.type === "select" || def.type === "costume" ? "select" : "input");
    const box = node("span",null,"em-control");
    const output = node("output",m.values[key]);
    if (def.type === "select") {
      for (const [value,caption] of Object.entries(def.choices)) control.add(new Option(caption,value));
    } else if (def.type === "costume") {
      row.classList.add("em-costume");
      control.add(new Option("Keep original",0));
      for (const [label, items] of saved.costumes.groups) {
        const group = node("optgroup");
        group.label = label;
        for (const item of items) group.append(new Option(item.name,item.id));
        control.append(group);
      }
      control.value = m.values[key];
      if (control.selectedIndex < 0) control.add(new Option(costumeName(m.values[key]),m.values[key]));
      const showChoice = () => {
        output.hidden = !Number(control.value);
        output.value = costumeName(Number(control.value));
      };
      control.value = m.values[key];
      showChoice();
      control.addEventListener("change",showChoice);
      name.append(output);
    } else if (def.type === "slider") {
      Object.assign(control,{type:"range",min:def.min,max:def.max,step:def.step});
      box.append(output);
    } else if (def.type === "toggle") {
      control.type = "checkbox";
      control.checked = m.values[key];
    } else {
      control.type = "text";
      control.maxLength = 200;
    }
    control.value = m.values[key];
    control.setAttribute("aria-label", def.label);
    control.oninput = () => {
      m.values[key] = def.type === "slider" ? control.valueAsNumber : def.type === "toggle" ? control.checked :
        def.type === "costume" ? Number(control.value) : control.value;
      if (def.type !== "costume") output.value = m.values[key];
      const hint = $("detail").querySelector(".em-story-hint");
      if (hint) hint.textContent = storyHint(m);
      $("entries").querySelector("[aria-pressed=true]").parentElement.classList.toggle("em-edited",edited(m));
      status();
    };
    box.append(control);
    row.append(name,box);
    return row;
  }
  function render() {
    entries();
    status();
    const m = selected, detail = $("detail");
    detail.hidden = !m && !!mods.length;
    if (detail.hidden) {
      detail.replaceChildren();
      return;
    }
    // animate() measures layout. Swapping in an empty detail panel first
    // would clamp the phone's scroll position while resetting options.
    const area = node("div");
    if (!m) {
      area.classList.add("em-empty");
      if (view) area.append(view.icon("cube"));
      area.append(node("h2","Install your first mod"),
        node("p",saved.mobile ? "Choose a mod ZIP from Files. After import, open its entry to set options and enable it."
          : "Import a ZIP or copy a mod into your mods folder and refresh the library."),
        button("Import ZIP",() => $("zip").click(),"p-main"));
      detail.replaceChildren(area);
      view?.animate(area);
      return;
    }
    const line = node("div",null,"em-line");
    line.append(node("h2",m.changed ? "Update pending" : m.enabled ? "Enabled" : "Disabled","p-title"));
    area.append(line);
    const name = node("div",null,"em-line em-name");
    name.append(node("h3",m.name));
    name.append(button(m.enabled ? "Disable" : "Enable",() => {
      m.enabled = !m.enabled;
      render();
      detail.querySelector(".em-name button").focus({preventScroll:true});
    }, "p-outline secondary"));
    area.append(name, node("small",m.author + "  /  v" + m.version + "  /  " + m.id));
    if (m.description) area.append(node("p",m.description));
    if (m.controls?.length) {
      const box = node("div",null,"em-play");
      const copy = node("span");
      copy.append(node("strong","Game changes"),node("br"),node("span",m.controls.join(" · ")),
        node("br"),node("small","Pack settings take priority while enabled. Your saved preferences are kept."));
      if (view) box.append(view.icon("options"));
      box.append(copy);
      area.append(box);
    }
    if (m.menu.length) {
      const hint = node("p",null,"em-play");
      if (view) hint.append(view.icon("pad"));
      hint.append(node("span",storyHint(m),"em-story-hint"));
      area.append(hint);
    }
    if (m.native) {
      const note = node("p","Native code · " + m.native + " · Restart the game after changes.","em-warning");
      if (view) note.prepend(view.icon("alert"));
      area.append(note);
    }
    if (m.field) area.append(node("p","3D quest · Restart the game after enabling or disabling this mod."));
    if (m.bundles.length) area.append(node("p","Replacement bundles · " + m.bundles.length + " · Restart the game after changes."));
    if (m.requires.length) area.append(node("p","Requires " + m.requires.join(", ")));
    if (m.conflicts.length) area.append(node("p","Conflicts with " + m.conflicts.join(", ")));
    if (Object.keys(m.options).length) {
      const heading = node("div",null,"em-line em-options");
      const reset = button("Reset defaults",() => {
        for (const [key, def] of Object.entries(m.options)) m.values[key] = def.default;
        render();
        detail.querySelector(".em-options button").focus({preventScroll:true});
      },"v-action secondary");
      if (view) reset.prepend(view.icon("undo"));
      heading.append(node("h2","Options","p-title"),reset);
      area.append(heading);
      for (const [key, def] of Object.entries(m.options)) area.append(field(m,key,def));
    }
    const info = node("details");
    info.append(node("summary","Package details"));
    if (!saved.mobile) info.append(node("p","Folder · " + m.folder));
    if (m.menu.length) info.append(node("p","Menu · " + m.menu.map(entry => entry.title).join(", ")));
    if (m.scenes) info.append(node("p",m.scenes + (m.scenes === 1 ? " scene" : " scenes") + (m.cast.length ? " · " + m.cast.join(", ") : "")));
    if (m.tables.length) info.append(node("p","Game tables · " + m.tables.join(", ")));
    info.append(node("code","SHA-256 · " + m.digest));
    const actions = node("div",null,"em-versions");
    if (m.previous) {
      actions.append(button("Restore v" + m.previous.version, () => {
        const review = versionReview(m,m.previous);
        dialog("Restore previous version",review,"Restore",() => run(async () => {
          await request("restore",JSON.stringify({id:m.id, digest:m.digest, prior:m.previous.digest}));
          await refresh(m.id);
        }));
      },"p-outline secondary"));
    }
    if (saved.mobile && !m.enabled && !saved.active.includes(m.id)) {
      actions.append(button("Remove", () => {
        const message = node("p","Remove " + m.name + (m.previous ? " and its previous version" : "") +
          " from this device? Saved options and game progress will stay.");
        dialog("Remove mod",message,"Remove",() => run(async () => {
          await request("remove" + (m.previous ? "?prior=" + m.previous.digest : ""),JSON.stringify(selection([m])[0]));
          await refresh();
        }));
      },"p-outline secondary"));
    }
    if (actions.childElementCount) info.append(actions);
    area.append(info);
    detail.replaceChildren(area);
    view?.animate(area);
  }
  function versionReview(current,incoming) {
    const body = node("div",null,"em-review");
    body.append(node("h3",incoming.name,"p-title"),
      node("p","v" + current.version + " → v" + incoming.version),
      node("p",current.author === incoming.author ? incoming.author : "Author changed from " + current.author + " to " + incoming.author + ".",
        current.author === incoming.author ? "" : "em-warning"),
      node("code","SHA-256 · " + incoming.digest.slice(0,16)),
      node("p","Your compatible options will carry over. You can switch back under Package details. Choose Apply changes to use the new files in game."));
    if (current.version === incoming.version)
      body.append(node("p","The version number is the same, but the files differ.","em-warning"));
    if (current.revision && current.revision !== incoming.revision)
      body.append(node("p","This version has a separate story checkpoint. Restore v" + current.version + " to resume your previous story.","em-warning"));
    if (incoming.native)
      body.append(node("p","Contains native code · " + incoming.native + ". Review its permissions on Apply.","em-warning"));
    return body;
  }
  async function request(path, body) {
    const response = await fetch("/external-mods/" + path, body === undefined ? {} :
      {method:"POST",body,headers:typeof body === "string" ? {"Content-Type":"application/json"} : {}});
    const result = await response.json();
    if (!response.ok) throw Error(result.detail || result.error || "Request failed");
    return result;
  }
  async function run(action, message = "Working…") {
    if (busy) return;
    busy = true;
    $("external-mods").inert = true;
    warn(message);
    try { await action(); }
    catch (err) {
      if (window.BunkerNotice) { status(); window.BunkerNotice(err.message,"error"); }
      else warn(err.message);
    }
    finally { busy = false; $("external-mods").inert = false; }
  }
  async function refresh(id, preserve = true) {
    const next = await request("library");
    const previous = mods;
    load(next,id || selected?.id);
    if (preserve) {
      // Keep unsaved edits to unchanged packs across imports and rescans.
      const ordered = [];
      for (const old of previous) {
        const row = mods.find(m => m.id === old.id);
        if (!row) continue;
        if (row.digest === old.digest) {
          row.enabled = old.enabled;
          row.values = old.values;
        } else if (row.id === id) {
          // An upgrade keeps its load position, including drafted prerequisites.
          row.enabled = old.enabled;
          for (const [key, def] of Object.entries(row.options)) {
            if (JSON.stringify(old.options[key]) === JSON.stringify(def)) row.values[key] = old.values[key];
          }
        }
        ordered.push(row);
      }
      mods = ordered.concat(mods.filter(m => !ordered.includes(m)));
      render();
    }
  }
  $("folder").onclick = () => {
    const body = node("div",null,"em-help");
    body.append($("install-instructions").content.cloneNode(true));
    if (!saved.mobile) body.querySelector("code").textContent = saved.folder;
    dialog("Install a mod",body,"",null,"Done");
  };
  $("import").onclick = () => $("zip").click();
  $("zip").onchange = () => {
    const file = $("zip").files[0];
    if (!file) return;
    const data = new FormData();
    data.append("file",file);
    $("zip").value = "";
    run(async () => {
      const item = await request("import",data);
      if (!item.review) return refresh(item.id);
      const body = versionReview(item.current,item.incoming);
      if (item.previous)
        body.append(node("p","This replaces the backup of v" + item.previous.version + "."));
      dialog("Review update",body,"Update files",() => run(async () => {
        await request("import?review=" + item.review,data);
        await refresh(item.id);
      },"Updating files…"));
      status();
    }, "Importing ZIP…");
  };
  $("refresh").onclick = () => run(() => refresh());
  $("find").oninput = render;
  $("earlier").onclick = () => move(-1);
  $("later").onclick = () => move(1);
  $("disable").onclick = () => { mods.forEach(m => m.enabled = false); render(); };
  $("undo").onclick = () => load(saved,selected?.id);
  function showChanges(review, m) {
    const old = originals.get(m.id);
    review.append(node("h3",m.name,"p-title"));
    function change(label, before, after) {
      const value = before + " → " + after;
      review.append(view ? view.metric(label,value) : node("p",label + " · " + value));
    }
    if (m.enabled !== old.enabled)
      change("Status",old.enabled ? "Enabled" : "Disabled",m.enabled ? "Enabled" : "Disabled");
    for (const [key,def] of Object.entries(m.options)) {
      if (old.values[key] === m.values[key]) continue;
      const display = value => {
        if (def.type === "select") return def.choices[value];
        if (def.type === "costume") return costumeName(value);
        if (def.type === "toggle") return value ? "On" : "Off";
        return value === "" ? "—" : value;
      };
      change(def.label,display(old.values[key]),display(m.values[key]));
    }
  }
  $("apply").onclick = () => {
    const review = node("div",null,"em-review");
    const enabled = mods.filter(m => m.enabled);
    review.replaceChildren(node("p", enabled.length ? "Load order · " + enabled.map(m => m.name).join(" → ") : "All external mods will be off."));
    for (const m of mods.filter(edited)) showChanges(review,m);
    for (const m of enabled.filter(m => m.changed))
      review.append(node("p",m.name + " · Switch to v" + m.version + " · " + m.digest.slice(0,12)));
    if ([...saved.mods,...mods].some(m => m.enabled && (m.tables.length || m.changesData)) || saved.errors.length)
      review.append(node("p","Changes to game data return you to the title screen. Back up your save before playing.","em-warning"));
    if (mods.some(m => m.deviceSettings && (edited(m) || m.changed) && (m.enabled || originals.get(m.id).enabled)))
      review.append(node("p","Restart the game after applying to load all player settings."));
    const plugins = enabled.filter(m => m.native);
    if (mods.some(m => m.field && (m.changed || m.enabled !== originals.get(m.id).enabled)))
      review.append(node("p","Restart the game after applying this change to reload the quest maps."));
    if ([...saved.mods,...mods].some(m => m.enabled && (m.native || m.bundles.length)))
      review.append(node("p","Native plugins and bundle changes take effect the next time the game starts."));
    for (const m of plugins) {
      const label = node("label",null,"choice");
      const check = node("input");
      check.type = "checkbox";
      check.onchange = () => { dlg.confirm.disabled = !!review.querySelector("input:not(:checked)"); };
      label.append(check,node("span","I trust " + m.name + " to run code with my account’s full permissions. " + m.native + " · " + m.digest.slice(0,12)));
      review.append(label);
    }
    const dlg = dialog("Review changes",review,"Apply changes",apply);
    dlg.confirm.disabled = !!plugins.length;
  };
  function apply() {
    run(async () => {
      const rows = selection(mods);
      for (const [i,m] of mods.entries()) if (m.native && m.enabled) rows[i].trust = m.digest;
      const result = await request("apply",JSON.stringify(rows));
      await refresh(selected?.id,false);
      const message = result.rebuilt ? "Game data rebuilt." : "Changes saved.";
      if (window.BunkerNotice) window.BunkerNotice(message);
      else warn(message);
    }, "Applying changes… Keep Pod Programs open.");
  }
  load(JSON.parse($("library").textContent),new URLSearchParams(location.search).get("mod"));
})();
