(() => {
  const grid = document.getElementById("grid");
  const $ = (id) => document.getElementById(id);
  const search = $("search"), channel = $("channel"), count = $("count");
  const selbar = $("selbar"), selcount = $("selcount"), clearAll = $("clear-all");
  const cards = () => [...grid.querySelectorAll(".vcard")];
  const live = () => cards().filter((c) => !c.classList.contains("removing"));

  function post(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    }).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
  }

  function refresh() {
    const q = search.value.trim().toLowerCase(), ch = channel.value;
    let shown = 0;
    live().forEach((c) => {
      const ok = (!q || c.dataset.text.includes(q)) && (!ch || c.dataset.channel === ch);
      c.hidden = !ok;
      if (ok) shown++;
    });
    const total = live().length;
    count.textContent = (shown === total ? total : shown + " of " + total) + (total === 1 ? " Video" : " Videos");
    $("empty").hidden = shown > 0;
    clearAll.disabled = total === 0;
    const sel = live().filter((c) => c.classList.contains("selected"));
    selbar.hidden = sel.length === 0;
    selcount.textContent = sel.length + " selected";
  }

  function fadeOut(els) {
    els.forEach((c) => c.classList.add("removing"));
    setTimeout(() => { els.forEach((c) => c.remove()); refresh(); }, 260);
    refresh();
  }

  grid.addEventListener("click", (e) => {
    const card = e.target.closest(".vcard");
    if (!card) return;
    if (e.target.closest(".vdel")) {
      post("/videos/" + card.dataset.id + "/delete")
        .then(() => fadeOut([card]))
        .catch(() => alert("Could not remove that video."));
    }
  });
  grid.addEventListener("change", (e) => {
    if (e.target.classList.contains("vsel")) {
      e.target.closest(".vcard").classList.toggle("selected", e.target.checked);
      refresh();
    }
  });

  $("del-selected").addEventListener("click", () => {
    const sel = live().filter((c) => c.classList.contains("selected"));
    if (!sel.length) return;
    post("/videos/bulk-delete", { ids: sel.map((c) => +c.dataset.id) })
      .then(() => fadeOut(sel))
      .catch(() => alert("Could not delete the selected videos."));
  });
  $("sel-none").addEventListener("click", () => {
    cards().forEach((c) => { c.classList.remove("selected"); c.querySelector(".vsel").checked = false; });
    refresh();
  });
  clearAll.addEventListener("click", () => {
    const n = live().length;
    if (!n || !confirm("Remove all " + n + " videos? This cannot be undone.")) return;
    post("/videos/clear").then(() => fadeOut(live())).catch(() => alert("Could not clear videos."));
  });

  search.addEventListener("input", refresh);
  channel.addEventListener("change", refresh);
  refresh();
})();
