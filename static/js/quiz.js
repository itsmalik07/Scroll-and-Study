/* Quiz interruption engine: counts active watch time, then (at a natural pause point) pauses the
 * feed and shows a flashcard overlay. Needs window.Feed and the feed:* events from feed.js. */
(function () {
  const overlay = document.getElementById("quiz");
  if (!overlay || !window.Feed) return;

  const MIN_S = +overlay.dataset.min || 45, MAX_S = +overlay.dataset.max || 120;   // random watch-time gap between quizzes
  const OVERDUE_S = 30;            // no natural pause by then: interrupt anyway
  const MAX_PER_SESSION = 10;
  const SNOOZE_S = 60;

  const $ = (sel) => overlay.querySelector(sel);
  const buttons = () => Array.from(overlay.querySelectorAll("button, input")).filter((el) => el.offsetParent !== null);
  const norm = (t) => t.toLowerCase().split(/\s+/).filter(Boolean).join(" ");
  const asked = [];
  let watchTotal = 0, studyTotal = 0, sessionId = null;
  fetch("/api/session", { method: "POST" }).then((r) => r.json()).then((d) => { sessionId = d.id; }).catch(() => {});
  // Running totals, so a repeated or lost beat is harmless. keepalive lets it finish while the page unloads.
  function beat() {
    if (sessionId === null) return;
    fetch("/api/session/" + sessionId, { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ watch_seconds: Math.round(watchTotal), study_seconds: Math.round(studyTotal) }) }).catch(() => {});
  }
  window.addEventListener("pagehide", beat);
  setInterval(beat, 30000);
  let watched = 0, target = rand(), streak = 0, open = false, shownAt = 0, card = null, lastTick = null;

  function rand() { return MIN_S + Math.random() * (MAX_S - MIN_S); }
  // A correct streak stretches the gap (up to 2x); a miss resets it.
  const gap = () => rand() * Math.min(2, 1 + 0.2 * streak);

  // Only time the video is really playing counts (not paused, hidden, or in a quiz).
  window.addEventListener("feed:timeupdate", (e) => {
    const now = performance.now();
    if (e.detail.playing && !open && lastTick !== null) { const dt = Math.min((now - lastTick) / 1000, 1); watched += dt; watchTotal += dt; }
    lastTick = now;
    if (watched >= target + OVERDUE_S) ask();
  });
  window.addEventListener("feed:ended", () => { if (watched >= target) ask(); });
  window.addEventListener("feed:active", () => { if (watched >= target) ask(); });  // scroll settled on a new video

  async function ask() {
    if (open || asked.length >= MAX_PER_SESSION) return;
    open = true;  // set first so the next tick can't start a second request
    let data;
    try {
      data = await (await fetch("/api/next-card?exclude=" + asked.join(","))).json();
    } catch (e) { data = {}; }
    if (!data.card) { open = false; watched = 0; target = SNOOZE_S * 5; return; }  // no cards (or offline): back off
    card = data.card;
    asked.push(card.id);
    $("#quiz-q").textContent = card.question;
    $("#quiz-a").textContent = card.answer;
    $("#quiz-answer").hidden = true;
    $("#quiz-grades").hidden = $("#quiz-next").hidden = $("#quiz-typed").hidden = $("#quiz-choices").hidden = true;
    $("#quiz-reveal").hidden = card.type !== "flip";
    $("#quiz-result").textContent = "";
    if (card.type === "choice") {
      const box = $("#quiz-choices");
      box.replaceChildren(...card.choices.slice().sort(() => Math.random() - 0.5).map((c) => {
        const b = document.createElement("button");
        b.type = "button"; b.textContent = c;
        return b;
      }));
      box.hidden = false;
    } else if (card.type === "typed") {
      $("#quiz-input").value = "";
      $("#quiz-typed").hidden = false;
    }
    overlay.hidden = false;
    Feed.pause("quiz");
    shownAt = performance.now();
    (buttons().find((el) => el.id !== "quiz-skip") || $("#quiz-skip")).focus();
  }

  // choice/typed cards grade themselves: show the verdict and answer, then Continue posts it.
  let pending = 0;
  function judge(correct) {
    pending = correct ? 2 : 0;
    $("#quiz-choices").hidden = $("#quiz-typed").hidden = true;
    $("#quiz-result").textContent = correct ? "Correct" : "Not quite";
    $("#quiz-answer").hidden = false;
    $("#quiz-next").hidden = false;
    $("#quiz-next").focus();
  }
  $("#quiz-choices").addEventListener("click", (e) => { if (e.target.tagName === "BUTTON") judge(e.target.textContent === card.answer); });
  $("#quiz-typed").addEventListener("submit", (e) => { e.preventDefault(); judge(norm($("#quiz-input").value) === norm(card.answer)); });
  $("#quiz-next").addEventListener("click", () => submit(pending));

  function close(nextGap) {
    studyTotal += (performance.now() - shownAt) / 1000;
    beat();
    overlay.hidden = true;
    open = false; watched = 0; target = nextGap; lastTick = null;
    Feed.resume("quiz");
  }

  $("#quiz-reveal").addEventListener("click", () => {
    $("#quiz-answer").hidden = false;
    $("#quiz-reveal").hidden = true;
    $("#quiz-grades").hidden = false;
    $("#quiz-grades button").focus();
  });

  $("#quiz-grades").addEventListener("click", (e) => {
    if (e.target.dataset.grade !== undefined) submit(Number(e.target.dataset.grade));
  });

  function submit(grade) {
    fetch("/api/review", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ card_id: card.id, session_id: sessionId, grade, response_ms: Math.round(performance.now() - shownAt) }),
    }).catch(() => {});  // shortcut: a failed review POST is dropped, add a retry queue if offline use matters
    streak = grade >= 2 ? streak + 1 : 0;
    close(gap());
  }

  const snooze = () => { if (open) close(SNOOZE_S); };  // shortcut: snoozes aren't logged yet, add with analytics (phase 4)
  $("#quiz-skip").addEventListener("click", snooze);

  overlay.addEventListener("keydown", (e) => {
    if (e.key === "Escape") return snooze();
    // 1-4 answers: grade a flip card (once revealed) or pick a multiple-choice option.
    const n = Number(e.key) - 1;
    if (n >= 0 && n < 4 && e.target.tagName !== "INPUT") {
      const target = $("#quiz-grades").hidden ? $("#quiz-choices").children[n] : $("#quiz-grades").children[n];
      if (target && target.offsetParent !== null) target.click();
    }
    if (e.key !== "Tab") return;  // focus trap
    const b = buttons(), first = b[0], last = b[b.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  });
})();
