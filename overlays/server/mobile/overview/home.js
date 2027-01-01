(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const all = selector => document.querySelectorAll(selector);
  const {Language, Text: t, Player: player} = JSON.parse(byId('model').textContent);
  byId('model').remove();
  const root = document.documentElement;
  root.lang = Language;
  let localized;
  try { localized = new Intl.NumberFormat(Language, {numberingSystem:'latn'}); }
  catch { localized = new Intl.NumberFormat('en'); }
  const fmt = n => localized.format(n);
  root.classList.toggle("guest", player.Guest);
  const message = (id, text) => {
    const target = byId(id);
    if (target.textContent !== text) target.textContent = text;
  };
  const action = name => document.querySelector('[data-go="'+name+'"]');
  const label = name => document.querySelector('[data-t="'+name+'"]');
  const frame = window.parent !== window;
  const panel = byId('panel');
  const system = byId('system');
  // WKWebView before iOS 15.4 has no native dialog support.
  const nativeDialog = typeof panel.showModal === 'function';
  const shell = document.querySelector('.shell');
  const shade = byId('shade');
  const isOpen = () => panel.hasAttribute('open');
  let state;
  function send(name) {
    // Only fixed button names leave the document. The hosts check each name
    // and the current native control state before carrying out an action.
    // updates:true tells a host this page shows its update offer and progress.
    if (frame) parent.postMessage({type:'bunker-home', action:name, waitForStatus:name==='ready', updates:true}, '*');
    else location.href = 'bunker-home://tap/' + name;
  }

  for (const el of all('[data-t]')) el.textContent = t[el.dataset.t];
  for (const el of all('[data-label]')) {
    el.title = t[el.dataset.label];
    el.setAttribute('aria-label',el.title);
  }
  for (const el of all('[data-art]')) {
    const src = player.Art[el.dataset.art];
    if (src) { el.src = src; el.hidden = false; }
  }
  if (!player.Art.Hero) action('users').classList.add('no-portrait');
  for (const el of all('[data-info]')) {
    const detail = byId(el.getAttribute('aria-controls'));
    el.setAttribute('aria-label',t.more+' · '+el.parentElement.querySelector('strong').textContent);
    el.onclick = () => {
      detail.hidden = !detail.hidden;
      el.setAttribute('aria-expanded',String(!detail.hidden));
      if (!detail.hidden) detail.scrollIntoView({block:'nearest'});
    };
  }
  for (const el of all('[data-go]')) {
    el.onclick = () => {
      if (!state || el.disabled) return;
      if (isOpen()) dismiss();
      send(el.dataset.choose==='true' ? 'files' : el.dataset.go);
    };
  }
  function bar(id, current, total, divisions) {
    const target = byId(id);
    if (!total) { target.hidden = true; return; }
    for (let i=0; i<divisions; i++) {
      const step = document.createElement('i');
      if (i < Math.round(current*divisions/total)) step.className = 'done';
      target.appendChild(step);
    }
    target.setAttribute('aria-hidden','true');
  }
  message('name',player.Guest ? t.guest : player.Name || t.player);
  label('level').hidden=player.Guest;
  byId('name').title = player.Name;
  label('player').hidden = !player.Name;
  const wallet = action('items');
  const stamina = player.Stamina, gauge = wallet.querySelector('.stamina i');
  const balances = [['gems',player.Free + player.Paid],['gold',player.Gold]];
  const started = Date.now();
  if (!player.Guest) {
    byId('gem-balance').title = t.free + ' ' + fmt(player.Free) + ' · ' + t.paid + ' ' + fmt(player.Paid);
  }
  function staminaNow() {
    if (player.Guest || !stamina) return null;
    if (!stamina.Limit || stamina.Milli >= stamina.Limit * 1000) return stamina.Milli / 1000;
    const elapsed = Math.max(0, Date.now() - started - stamina.Delay);
    return Math.min(stamina.Limit, stamina.Milli / 1000 + elapsed / stamina.MillisPerUnit);
  }
  let walletWidth;
  function fitWallet() {
    const width = wallet.clientWidth;
    if (!width || width===walletWidth) return;
    walletWidth = width;
    const value = staminaNow(), limit = stamina?.Limit;
    function fill(format, divider) {
      for (const [id,n] of balances) message(id,player.Guest ? '—' : format(n));
      message('stamina',value == null ? '—' : format(Math.floor(value)) + (limit ? divider + format(limit) : ''));
    }
    wallet.classList.remove('tight','plain','condensed');
    fill(fmt, ' / ');
    if (wallet.scrollWidth>width) fill(fmt,'/');
    if (wallet.scrollWidth>width) wallet.classList.add('tight');
    if (wallet.scrollWidth>width) fill(String,'/');
    if (wallet.scrollWidth>width) wallet.classList.add('plain');
    if (wallet.scrollWidth>width) wallet.classList.add('condensed');
    gauge.hidden = value == null || !limit;
    if (!gauge.hidden) gauge.firstElementChild.style.transform = 'scaleX(' + Math.min(1, value / limit) + ')';
  }
  function updateStamina() {
    walletWidth = null;
    fitWallet();
    const value = staminaNow();
    if (value == null || !stamina.Limit || value >= stamina.Limit) return;
    const wait = Math.max(0, started + stamina.Delay - Date.now()) + (1 - value % 1) * stamina.MillisPerUnit;
    setTimeout(updateStamina,Math.min(3600000, Math.ceil(wait) + 5));
  }
  if (window.ResizeObserver) new ResizeObserver(fitWallet).observe(wallet);
  else window.addEventListener('resize',fitWallet);
  updateStamina();
  // The font can finish after the first layout without changing the wallet width.
  if (document.fonts) document.fonts.ready.then(() => { walletWidth = null; fitWallet(); });
  const story = player.Story;
  message('story-label', [story.Season, story.Number ? t.chapter : ''].filter(Boolean).join('   /   ') || t.story);
  byId('story-label').hidden = !story.Number && !story.Season;
  message('story-title',story.Title || (player.Guest ? t.start : t.story));
  message('story-count',story.Progress.Total ? t.quests : t.open);
  bar('quest-bar',story.Progress.Done,story.Progress.Total,Math.min(20,story.Progress.Total));
  const content = player.Content;
  const available = content.Items?.Total > 0;
  const isCalendar = content.Mode === 'calendar';
  const isCustom = content.Mode === 'custom';
  const title = isCustom && available && !content.Items.Done ? t.storyOnly :
    ({all:t.every,calendar:t.following,custom:t.custom})[content.Mode] || t.setup;
  message('mode', title);
  message('event', isCalendar ? t.loop : !content.Mode || content.Mode === 'setup' ? t.choices :
    !available ? t.manage : isCustom ? t.openCount : t.counts);
  const graphic = document.querySelector('.promo-graphic');
  if (player.Art.Banner && content.Banner) {
    graphic.alt = content.Banner;
    action('patcher').title = content.Banner;
  }
  if (isCalendar) bar('weeks',content.Week,content.Weeks,24);
  else if (isCustom && available) bar('weeks',content.Items.Done,content.Items.Total,24);
  else byId('weeks').hidden = true;
  const daily = player.Daily;
  document.querySelector('.ring').hidden = !daily.Total;
  label('remaining').hidden = !daily.Total;
  if (daily.Total) {
    const tally=fmt(daily.Done)+'/'+fmt(daily.Total);
    byId('number').style.setProperty('--digits',tally.length);
    message('number',tally);
    byId('daily').setAttribute('stroke-dasharray',(100*daily.Done/daily.Total)+' 100');
  } else label('daily').textContent = t.missions;
  const team = document.querySelector('.team');
  for (const src of player.Art.Team) {
    if (!src) continue;
    const face = document.createElement('img');
    face.alt = '';
    face.src = src;
    team.appendChild(face);
    team.hidden = false;
  }
  message('formation',player.Team.Slot ? t.team : t.decks);
  label('power').hidden = !player.Team.Power && !!player.Team.Slot;
  if (!player.Team.Slot) label('power').textContent=t.deckHint;
  for (const [route,n] of [['weapons',player.Weapons],['costumes',player.Costumes]]) {
    const tile=action(route);
    if (n.Total) {
      tile.querySelector('small').textContent=fmt(n.Done)+' / '+fmt(n.Total);
      tile.querySelector('.track').style.setProperty('--filled', (100*n.Done/n.Total)+'%');
    } else tile.querySelector('.track').hidden=true;
  }
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  let paused = false;
  let restTimer;
  function rest() {
    clearTimeout(restTimer);
    root.classList.toggle('rest',true);
  }
  function wake() {
    if (document.hidden || state?.covered || root.classList.contains('still')) return rest();
    root.classList.toggle('rest',false);
    clearTimeout(restTimer);
    restTimer = setTimeout(rest, 1500);
  }
  addEventListener('blur',rest);
  function motion() {
    const still = paused || reduce.matches || !!state?.reducedMotion;
    if (root.classList.contains('still') !== still) {
      root.classList.toggle('still',still);
      wake();
    }
    byId('motion').hidden = reduce.matches || !!state?.reducedMotion;
    byId('motion').querySelector('use').setAttribute('href',paused ? '#play' : '#pause');
    label('motion').textContent = paused ? t.resume : t.motion;
  }
  byId('motion').onclick = () => { paused = !paused; motion(); };
  if (reduce.addEventListener) reduce.addEventListener('change',motion);
  else reduce.addListener(motion);
  function visibility() {
    const suspended = document.hidden || !!state?.covered;
    root.classList.toggle('suspended',suspended);
    if (!suspended) return;
    rest();
    // Commit the pause even if a hidden WebView no longer paints frames.
    const dial = document.querySelector('.ambient-dial')?.getAnimations?.()[0];
    if (dial?.pending && dial.playState === 'paused') dial.currentTime = dial.currentTime ?? 0;
  }
  document.addEventListener('visibilitychange',visibility);
  visibility();
  motion();
  wake();

  function position() {
    const r=system.getBoundingClientRect();
    panel.style.setProperty('--anchor',Math.round(r.right)+'px');
  }
  system.onclick = () => {
    position();
    if (nativeDialog) panel.showModal();
    else {
      panel.setAttribute('open','');
      shade.hidden = false;
      byId('dismiss').focus();
      shell.setAttribute('aria-hidden','true');
    }
    panel.scrollTop=0;
    system.setAttribute('aria-expanded','true');
  };
  window.addEventListener('resize',position);
  function closed() {
    system.setAttribute('aria-expanded','false');
    system.focus({preventScroll:true});
  }
  function dismiss() {
    if (nativeDialog) { panel.close(); return; }
    panel.removeAttribute('open');
    shade.hidden = true;
    shell.removeAttribute('aria-hidden');
    closed();
  }
  panel.onclose = closed;
  byId('dismiss').onclick = shade.onclick = dismiss;
  panel.onclick = e => { if (e.target===panel) dismiss(); };
  const notification = byId('notification');
  const BRIEF = 1200;
  let noticeFocus, noticeTimer;
  // A step that ends quickly (opening a program) needs no message.
  function announce(text, working) {
    clearTimeout(noticeTimer);
    if (text && working && notification.hidden) noticeTimer = setTimeout(showNotice, BRIEF, text);
    else showNotice(text);
  }
  function showNotice(text) {
    if (text && !notification.contains(document.activeElement)) noticeFocus = document.activeElement;
    const restore = !text && notification.contains(document.activeElement);
    notification.hidden = !text;
    message('notice', text);
    if (restore && noticeFocus?.isConnected) noticeFocus.focus({preventScroll:true});
  }
  function dismissNotice() {
    showNotice('');
    if (frame) send('dismiss-notice');
  }
  byId('dismiss-notice').onclick = dismissNotice;
  // A host that installs updates passes the offer or the running install
  // as ready-made text: {title, detail, progress, working, actions:{name:label}}.
  // While working only Cancel can be offered (a download that can stop).
  // available:true (with or without the rest) shows the header's Update icon,
  // also once Later put the offer away; the icon asks for it back (update-show).
  // Only these action names leave the page, as update-<name>.
  const updateBox = byId('update');
  const updateActions = ['install','compile','builder','notes','later','skip','cancel'];
  for (const b of updateBox.querySelectorAll('[data-update]')) {
    b.onclick = () => { if (state?.update?.actions?.[b.dataset.update]) send('update-' + b.dataset.update); };
  }
  let updateFocus;
  const updateIcon = byId('update-icon');
  updateIcon.onclick = () => {
    if (!updateBox.hidden) updateBox.querySelector('.update-actions button:not([hidden])')?.focus();
    else if (state?.update?.available) send('update-show');
  };
  function showUpdate(update) {
    updateIcon.hidden = !update?.available || !!update.working;
    const visible = !!update?.title;
    if (visible && updateBox.hidden && !updateBox.contains(document.activeElement)) updateFocus = document.activeElement;
    const restore = !visible && updateBox.contains(document.activeElement);
    updateBox.hidden = !visible;
    if (!visible) {
      if (restore && updateFocus?.isConnected) updateFocus.focus({preventScroll:true});
      return;
    }
    message('update-title', update.title);
    message('update-detail', update.detail || '');
    updateBox.classList.toggle('working', !!update.working);
    const meter = byId('update-meter');
    const progress = Number.isFinite(update.progress) ? Math.max(0, Math.min(100, update.progress)) : null;
    meter.hidden = progress === null;
    if (progress !== null) {
      meter.style.setProperty('--done', progress / 100);
      meter.setAttribute('aria-valuenow', String(Math.round(progress)));
    }
    for (const name of updateActions) {
      const b = updateBox.querySelector('[data-update="'+name+'"]');
      const text = update.actions?.[name] || '';
      b.hidden = !text;
      // Later is the banner's close button: its text names the icon.
      if (b.classList.contains('update-close')) { b.setAttribute('aria-label', text); b.title = text; }
      else if (text && b.textContent !== text) b.textContent = text;
    }
    byId('update-line').hidden = !update.detail && !update.actions?.notes;
  }
  document.addEventListener('keydown',e=>{
    if (e.repeat || e.altKey || e.ctrlKey || e.metaKey || e.defaultPrevented) return;
    if (isOpen()) {
      const info = panel.querySelector('[data-info][aria-expanded="true"]');
      if (e.key==='Escape' && info && !e.isComposing) {
        e.preventDefault();
        info.click();
        info.focus({preventScroll:true});
        return;
      }
      if (nativeDialog) return;
      if (e.key==='Escape') { e.preventDefault(); dismiss(); }
      if (e.key==='Tab') {
        const controls = Array.from(panel.querySelectorAll('button:enabled')).filter(b=>b.offsetWidth);
        const first = controls[0], last = controls[controls.length-1];
        if (e.target===(e.shiftKey ? first : last)) {
          e.preventDefault();
          (e.shiftKey ? last : first).focus();
        }
      }
      return;
    }
    if (e.key==='Escape' && !updateBox.hidden && state?.update?.actions?.later && !state.update.working && !e.isComposing && !e.shiftKey) {
      e.preventDefault();
      send('update-later');
      return;
    }
    if (e.key==='Escape' && !notification.hidden && !e.isComposing && !e.shiftKey) {
      e.preventDefault();
      dismissNotice();
      return;
    }
    // Back from an in-game overlay resumes play. From a cold start there
    // is no previous screen, so Escape must never deploy or quit.
    if (e.key==='Escape' && state?.inGame && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      action('deploy').click();
      return;
    }
    if (e.key==='Enter' && e.target===document.body) {
      e.preventDefault();
      action('deploy').click();
    }
  });

  // Hosts deliver small status changes independently of the player snapshot.
  // Never replace the page or move focus during the launcher's status poll.
  // A host shows the page once window.bunkerDrawn is set: its pictures, font and first status are on a
  // finished frame. A page kept from drawing gets no frames, so the wait for them is limited.
  window.bunkerDrawn = false;
  const loaded = Promise.all([document.fonts?.load('1em "Source Code Pro"'),
    ...Array.from(document.images).filter(i => i.src).map(i => i.decode?.())].map(p => Promise.resolve(p).catch(() => {})));
  const frames = n => new Promise(done => {
    const next = () => n-- ? requestAnimationFrame(next) : done();
    next();
    setTimeout(done, 500);
  });
  const drawn = () => loaded.then(() => frames(3)).then(() => { window.bunkerDrawn = true; });
  let busySince = null, controlsTimer;
  window.bunkerStatus = function(next) {
    // A dismissed notice must stay dismissed through identical status polls.
    if (next.notice !== state?.notice) announce(next.notice || '', next.busy);
    if (JSON.stringify(next.update || null) !== JSON.stringify(state?.update || null)) showUpdate(next.update);
    const first = !state;
    state = next;
    visibility();
    const dark = next.dark === true;
    root.dataset.theme = dark ? 'dark' : 'light';
    root.classList.toggle('desktop',!!next.desktop);
    document.querySelector('.edition').hidden = !next.desktop;
    action('close').hidden = !next.canClose;
    byId('sun').setAttribute('href', dark ? '#light' : '#dark');
    message('platform', next.platform || '');
    message('device', next.platform || '');
    message('files-state',next.files || '');
    message('intro-files',next.files || t.files);
    message('server-state',next.server || '');
    message('save-state',(next.save || '').replace(/(\d) ([^ ]+)$/, '$1\u00a0$2'));
    message('index-state',next.index || '');
    // Dimming everything for a moment (a program closing) would only flicker.
    // The host turns taps away meanwhile.
    clearTimeout(controlsTimer);
    busySince = next.busy ? busySince ?? (first ? 0 : Date.now()) : null;
    const settle = next.busy && !next.play && next.ready !== false ? busySince + BRIEF - Date.now() : 0;
    if (settle > 0) controlsTimer = setTimeout(controls, settle);
    else controls();
    if (first) drawn();
    system.classList.toggle('working',!!next.busy);
    motion();
    return true;
  };
  function controls() {
    const next = state;
    const setup = !next.inGame && next.ready === false && !next.remote && (next.canChoose || !!next.busy);
    root.classList.toggle('setup',setup);
    label('deploy').textContent=next.play || (setup ? t.chooseFiles : next.inGame ? t.return : t.deploy);
    label('change').textContent=setup ? t.choose : t.change;
    action('deploy').dataset.choose=String(setup);
    action('deploy').classList.toggle('return',!!next.inGame&&!setup);
    if (player.Guest) message('name',setup ? t.files : next.remote || t.guest);
    for (const b of all('[data-go]')) {
      switch(b.dataset.go) {
        case 'files': b.disabled=!next.canChoose || !!next.busy; break;
        case 'server': b.disabled=!!next.busy; break;
        case 'deploy': b.disabled=!!next.busy || !(setup ? next.canChoose : next.canPlay); break;
        case 'items': case 'costumes': case 'weapons': case 'decks': case 'missions': case 'story':
          b.disabled=!!next.busy || !next.canEdit || player.Guest && !next.remote; break;
        case 'archive': b.disabled=!!next.busy || !next.canArchive; break;
        case 'options': case 'theme': case 'close': break;
        default: b.disabled=!!next.busy || !next.canEdit;
      }
    }
  }
  window.bunkerBack = function() {
    if (isOpen()) dismiss();
    else if (!updateBox.hidden && state?.update?.actions?.later && !state.update.working) send('update-later');
    else if (!notification.hidden) dismissNotice();
    else return false;
    return true;
  };
  if (frame) {
    addEventListener('message',e=>{
      if (e.source!==parent || e.data?.type!=='bunker-status') return;
      const first = !state;
      window.bunkerStatus(e.data.status);
      if (first) send('painted');
    });
    send('ready');
  }
})();
