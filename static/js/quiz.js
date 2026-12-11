/* Quiz interruption engine: counts active watch time, then (at a natural pause point) pauses the
 * feed and shows a flashcard overlay. Needs window.Feed and the feed:* events from feed.js. */
(function () {
  const overlay = document.getElementById("quiz");
  if (!overlay || !window.Feed) return;

  const MIN_S = 45, MAX_S = 120;   // random watch-time gap between quizzes
  const OVERDUE_S = 30;            // no natural pause by then: interrupt anyway
  const MAX_PER_SESSION = 10;
  const SNOOZE_S = 60;

  const $ = (sel) => overlay.querySelector(sel);
  const buttons = () => Array.from(overlay.querySelectorAll("button:not([hidden])"));
  const asked = [];
  let watched = 0, target = rand(), streak = 0, open = false, shownAt = 0, card = null, lastTick = null;

  function rand() { return MIN_S + Math.random() * (MAX_S - MIN_S); }
  // A correct streak stretches the gap (up to 2x); a miss resets it.
  const gap = () => rand() * Math.min(2, 1 + 0.2 * streak);

  // Only time the video is really playing counts (not paused, hidden, or in a quiz).
  window.addEventListener("feed:timeupdate", (e) => {
    const now = performance.now();
    if (e.detail.playing && !open && lastTick !== null) watched += Math.min((now - lastTick) / 1000, 1);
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
    $("#quiz-reveal").hidden = false;
    $("#quiz-grades").hidden = true;
    overlay.hidden = false;
    Feed.pause("quiz");
    shownAt = performance.now();
    $("#quiz-reveal").focus();
  }

  function close(nextGap) {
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
    const grade = e.target.dataset.grade;
    if (grade === undefined) return;
    fetch("/api/review", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ card_id: card.id, grade: Number(grade), response_ms: Math.round(performance.now() - shownAt) }),
    }).catch(() => {});  // shortcut: a failed review POST is dropped, add a retry queue if offline use matters
    streak = grade >= 2 ? streak + 1 : 0;
    close(gap());
  });

  const snooze = () => { if (open) close(SNOOZE_S); };  // shortcut: snoozes aren't logged yet, add with analytics (phase 4)
  $("#quiz-skip").addEventListener("click", snooze);

  overlay.addEventListener("keydown", (e) => {
    if (e.key === "Escape") return snooze();
    if (e.key !== "Tab") return;  // focus trap
    const b = buttons(), first = b[0], last = b[b.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  });
})();
