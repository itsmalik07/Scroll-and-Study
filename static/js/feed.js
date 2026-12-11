/* Feed controller: snap-scroll, one active player, small player pool,
 * reason-based pause/resume so other modules (the quiz) can lock playback.
 * Emits on window: feed:active, feed:timeupdate, feed:ended. */
(function () {
  const feed = document.getElementById("feed");
  if (!feed) return;

  const slides = Array.from(feed.querySelectorAll(".slide"));
  const muteBtn = document.getElementById("mute-btn");
  const POOL_BEHIND = 1, POOL_AHEAD = 1;  // keep active +/- neighbours loaded (cued) for instant start
  const TICK_MS = 250;

  const players = new Map();   // index -> { player, ready }
  const reasons = new Set();   // why playback is currently held: user | hidden | quiz | ...
  let active = -1;
  let muted = true;            // browsers only allow muted autoplay until a user gesture
  let volume = 100;            // 0-100, remembered across mute toggles
  let scrubbing = false;

  // ---- YouTube API loading -------------------------------------------------
  const apiReady = new Promise((resolve) => {
    if (window.YT && window.YT.Player) return resolve();
    const prev = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => { if (prev) prev(); resolve(); };
    const tag = document.createElement("script");
    tag.src = "https://www.youtube.com/iframe_api";
    document.head.appendChild(tag);
  });

  // ---- Player pool ---------------------------------------------------------
  function mount(i) {
    if (players.has(i) || i < 0 || i >= slides.length) return;
    const slide = slides[i];
    const holder = slide.querySelector(".mount");
    const el = document.createElement("div");
    holder.appendChild(el);
    const entry = { player: null, ready: false };
    players.set(i, entry);
    apiReady.then(() => {
      if (players.get(i) !== entry) return;  // unmounted while the API loaded
      entry.player = new YT.Player(el, {
        videoId: slide.dataset.videoId,
        width: "100%",
        height: "100%",
        playerVars: { playsinline: 1, controls: 0, rel: 0, modestbranding: 1,
                      disablekb: 1, fs: 0, iv_load_policy: 3, origin: location.origin },
        events: {
          onReady: () => {
            entry.ready = true;
            entry.player.setVolume(volume);
            muted ? entry.player.mute() : entry.player.unMute();
            slide.querySelector(".thumb").style.visibility = "hidden";
            applyPlayback();
          },
          onStateChange: (e) => {
            if (i === active && e.data === YT.PlayerState.ENDED) onEnded(i);
          },
          // 2 bad id, 5 html5 error, 100 removed/private, 101/150 embedding disabled by the owner
          onError: () => { if (i === active) skipToNext(i); },
        },
      });
    });
  }

  function unmount(i) {
    const entry = players.get(i);
    if (!entry) return;
    players.delete(i);
    try { entry.player && entry.player.destroy(); } catch (e) { /* already gone */ }
    const slide = slides[i];
    slide.querySelector(".mount").innerHTML = "";
    slide.querySelector(".thumb").style.visibility = "visible";
  }

  function syncPool() {
    for (const i of Array.from(players.keys())) {
      if (i < active - POOL_BEHIND || i > active + POOL_AHEAD) unmount(i);
    }
    for (let i = active - POOL_BEHIND; i <= active + POOL_AHEAD; i++) mount(i);
  }

  // ---- Playback lifecycle --------------------------------------------------
  function applyPlayback() {
    const hold = reasons.size > 0;
    players.forEach((entry, i) => {
      if (!entry.ready) return;
      if (i === active && !hold) entry.player.playVideo();
      else entry.player.pauseVideo();
    });
    slides.forEach((s, i) => s.classList.toggle("user-paused", i === active && reasons.has("user")));
  }

  function pause(reason) { reasons.add(reason || "api"); applyPlayback(); }
  function resume(reason) { reasons.delete(reason || "api"); applyPlayback(); }

  function setActive(i) {
    if (i === active) return;
    active = i;
    reasons.delete("user");  // a new video always starts playing
    syncPool();
    applyPlayback();
    window.dispatchEvent(new CustomEvent("feed:active", { detail: { index: i, videoId: slides[i].dataset.videoId } }));
  }

  // Shorts loop until the user scrolls away. Looping is done here rather than with the loop=1
  // player param so that "video finished" is always reported (the quiz engine can use it).
  function onEnded(i) {
    window.dispatchEvent(new CustomEvent("feed:ended", { detail: { index: i, videoId: slides[i].dataset.videoId } }));
    const e = players.get(i);
    if (e && e.ready) { e.player.seekTo(0, true); if (!reasons.size) e.player.playVideo(); }
  }

  function skipToNext(i) {
    const next = slides[i + 1];
    if (next) next.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }

  // ---- Which slide is on screen --------------------------------------------
  const io = new IntersectionObserver((entries) => {
    entries.forEach((en) => { if (en.isIntersecting) setActive(Number(en.target.dataset.index)); });
  }, { root: feed, threshold: 0.7 });
  slides.forEach((s) => io.observe(s));

  document.addEventListener("visibilitychange", () => {
    document.hidden ? pause("hidden") : resume("hidden");
  });

  // ---- Controls ------------------------------------------------------------
  slides.forEach((slide, i) => {
    slide.querySelector(".tap").addEventListener("click", () => {
      reasons.has("user") ? resume("user") : pause("user");
    });

    const scrub = slide.querySelector(".scrub");
    const seekTo = (allowAhead) => {
      const entry = players.get(i);
      if (!entry || !entry.ready) return;
      const dur = entry.player.getDuration();
      if (dur) entry.player.seekTo((scrub.value / 1000) * dur, allowAhead);
    };
    scrub.addEventListener("input", () => { scrubbing = true; seekTo(false); });
    scrub.addEventListener("change", () => { seekTo(true); scrubbing = false; });
  });

  function renderMute() {
    muteBtn.innerHTML = muted ? "&#128263;" : "&#128266;";
    muteBtn.setAttribute("aria-label", muted ? "Unmute" : "Mute");
  }
  const volumeSlider = document.getElementById("volume");
  function applyAudio() {
    players.forEach((e) => {
      if (!e.ready) return;
      e.player.setVolume(volume);
      muted ? e.player.mute() : e.player.unMute();
    });
    volumeSlider.value = muted ? 0 : volume;
    renderMute();
  }
  muteBtn.addEventListener("click", () => {
    muted = !muted;
    if (!muted && volume === 0) volume = 50;  // unmuting from zero should be audible
    applyAudio();
  });
  volumeSlider.addEventListener("input", () => {
    volume = Number(volumeSlider.value);
    muted = volume === 0;
    applyAudio();
  });
  applyAudio();

  // ---- Time updates (also drives the quiz trigger engine) ------------------
  setInterval(() => {
    const entry = players.get(active);
    if (!entry || !entry.ready) return;
    const dur = entry.player.getDuration();
    const cur = entry.player.getCurrentTime();
    const playing = entry.player.getPlayerState() === YT.PlayerState.PLAYING;
    if (dur && !scrubbing) slides[active].querySelector(".scrub").value = Math.round((cur / dur) * 1000);
    window.dispatchEvent(new CustomEvent("feed:timeupdate", {
      detail: { index: active, videoId: slides[active].dataset.videoId, current: cur, duration: dur, playing },
    }));
  }, TICK_MS);

  // Imperative controls for the active video. pause()/play() use the "api" hold; the quiz engine
  // uses pause("quiz")/resume("quiz") so it never fights with a user tap-to-pause.
  window.Feed = { pause, resume, play: (reason) => resume(reason), get active() { return active; }, get paused() { return reasons.size > 0; } };

  // Keep the initial position at the top and start playback of slide 0.
  setActive(0);
})();
