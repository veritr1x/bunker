// Size the comparison panel independently of the camera. Keep the desktop
// preference for the current Archive session and use the stack on phones.
(() => {
  const studio = document.querySelector(".af-actor"), grip = studio.querySelector(".actor-split");
  const library = document.getElementById("actor-library"), {store} = window.BunkerAppearance;
  const key = "studio-width", max = 53;
  let percent = Number(store(key)), pending, offset;
  const min = () => Math.max(27,Math.ceil(33000 / studio.clientWidth));
  const current = () => Math.round(library.clientWidth * 100 / studio.clientWidth);
  function update() {
    if (!grip.offsetWidth) return;
    grip.setAttribute("aria-valuemin",min());
    grip.setAttribute("aria-valuemax",max);
    grip.setAttribute("aria-valuenow",current());
  }
  function resize(value) {
    percent = value ? Math.min(max,Math.max(min(),value)) : 0;
    if (percent) studio.style.setProperty("--tray",percent + "%");
    else studio.style.removeProperty("--tray");
    store(key,percent);
  }
  if (percent >= 27 && percent <= max) studio.style.setProperty("--tray",percent + "%");
  new ResizeObserver(update).observe(library);
  grip.addEventListener("pointerdown", event => {
    if (!event.isPrimary || event.button !== 0) return;
    offset = event.clientX - library.getBoundingClientRect().left;
    grip.setPointerCapture(event.pointerId);
    grip.classList.add("dragging");
  });
  grip.addEventListener("pointermove", event => {
    if (!grip.hasPointerCapture(event.pointerId)) return;
    const width = studio.getBoundingClientRect().right - event.clientX + offset;
    cancelAnimationFrame(pending);
    pending = requestAnimationFrame(() => resize(Math.round(100 * width / studio.clientWidth)));
  });
  grip.addEventListener("lostpointercapture", () => grip.classList.remove("dragging"));
  grip.addEventListener("dblclick", () => resize(0));
  grip.addEventListener("keydown", event => {
    const step = event.shiftKey ? 5 : 1;
    const widths = {ArrowLeft:current()+step, ArrowRight:current()-step, Home:min(), End:max, Enter:0};
    if (!Object.hasOwn(widths,event.key)) return;
    event.preventDefault();
    resize(widths[event.key]);
  });
})();
