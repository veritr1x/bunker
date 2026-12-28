// Shared by the launcher's embedded Pod Programs pages and the mobile page.
// A jump ends the selected chapter. Rewind starts it, after a server review.
function installLunarRewind(post, busy, show, output, words) {
  var node = function(id) { return document.getElementById(id); };
  var target = node("target"), review = node("reviewRewind"), apply = node("confirmRewind");
  var cancel = node("cancelRewind"), ticket = "", selection = "";
  if (!target) return;
  function reset() {
    ticket = selection = "";
    review.hidden = node("jump").hidden = node("preview").hidden = false;
    apply.hidden = cancel.hidden = true;
    show(output, "");
  }
  function working(active) {
    target.disabled = active;
    busy(active);
  }
  function failed(msg) {
    working(false);
    reset();
    show(output, msg || words.failed, true);
  }
  target.addEventListener("change", reset);
  cancel.addEventListener("click", reset);
  review.addEventListener("click", function() {
    var option = target.options[target.selectedIndex];
    if (!option || !option.dataset.start) return;
    selection = "quest=" + option.dataset.start + "&route=" + option.value.split(":")[1];
    working(true);
    show(output, words.working);
    post("story/review?" + selection).then(function(r) {
      if (!r.ok || !r.ticket) return failed(r.error);
      working(false);
      ticket = r.ticket;
      review.hidden = node("jump").hidden = node("preview").hidden = true;
      apply.hidden = cancel.hidden = false;
      var counts = words.rewind_counts.replace("{reset}",r.reset).replace("{carried}",r.carried);
      show(output, option.textContent + " — " + counts + " " + words.rewind_info);
    }).catch(function() { failed(); });
  });
  apply.addEventListener("click", function() {
    if (!ticket) return;
    var path = "story/rewind?" + selection + "&ticket=" + encodeURIComponent(ticket);
    ticket = "";
    working(true);
    show(output, words.working);
    post(path).then(function(r) {
      if (!r.ok) return failed(r.error);
      working(false);
      reset();
      show(output, words.rewind_done);
    }).catch(function() { failed(); });
  });
}
