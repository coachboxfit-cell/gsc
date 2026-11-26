/* GSC Content Scout dashboard - vanilla JS, no build step. */
(() => {
  "use strict";

  const TEAM = window.SCOUT_TEAM || null; // hosted on claude.ai for the team (see team.js)
  const SERVED = !TEAM && location.protocol.startsWith("http");
  const BASE = SERVED ? "/" : "../";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const media = (u) => {
    if (!u || typeof u !== "string") return "";
    if (u.startsWith("/_blob/")) return u;            // team mode: asset store
    if (TEAM || !u.startsWith("data/")) return "";      // never load anything else
    return BASE + u;
  };
  const igUrl = (u) => (typeof u === "string" && u.startsWith("https://www.instagram.com/") ? u : "#");
  const num = (n) => (n == null ? "–" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e4 ? Math.round(n / 1e3) + "K" : n >= 1e3 ? (n / 1e3).toFixed(1) + "K" : String(n));
  const xfmt = (x) => (x == null ? "–" : x.toFixed(x >= 10 ? 0 : 1) + "×");

  const PILLAR_COLORS = {
    education: "#3d8bff", entertainment: "#ff3d8b", product: "#ff5a1f", "social-proof": "#12d6b0",
    lifestyle: "#ffd23f", community: "#7b5cff", promo: "#ff7a45", founder: "#b36bff", "culture-trend": "#00bbf9",
  };

  let REPORT = window.SCOUT_REPORT || null;
  let PROGRESS = null;
  const S = { accounts: {}, posts: {}, lastSeq: 0, live: {}, brand: null, ideaFilter: {} };

  // ================================================================ data
  function index() {
    S.accounts = {};
    S.posts = {};
    if (!REPORT) return;
    REPORT.accounts.forEach((a) => (S.accounts[a.handle] = a));
    REPORT.posts.forEach((p) => (S.posts[p.id] = p));
  }

  async function getJSON(url) {
    const r = await fetch(url, { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }

  async function refreshReport() {
    if (!SERVED) return;
    try {
      const rep = await getJSON("/api/report");
      if (rep) { REPORT = rep; index(); renderAll(); }
    } catch (e) { /* server not ready yet */ }
  }

  let lastProgressStamp = 0, lastReportFetch = 0;
  async function pollProgress() {
    if (!SERVED) return;
    try {
      PROGRESS = await getJSON("/api/progress");
      ingestEvents(PROGRESS.events || []);
      renderMeter();
      renderRail();
      const now = Date.now();
      if (PROGRESS.updated_at !== lastProgressStamp && now - lastReportFetch > 4000) {
        lastProgressStamp = PROGRESS.updated_at;
        lastReportFetch = now;
        refreshReport();
      }
      if (PROGRESS.status === "running" && Theater.mode !== "live" && !Theater.userPicked) Theater.setMode("live");
    } catch (e) { /* ignore */ }
    setTimeout(pollProgress, PROGRESS && PROGRESS.status === "running" ? 1200 : 4000);
  }

  // ================================================================ header meter
  function renderMeter() {
    const st = REPORT ? REPORT.stats : null;
    const limit = (REPORT && REPORT.limit) || (PROGRESS && PROGRESS.limit) || 15;
    const nAcc = REPORT ? REPORT.accounts.length : PROGRESS ? Object.keys(PROGRESS.accounts || {}).length : 0;
    const target = nAcc * limit;
    let done = st ? st.analyzed : 0;
    if (PROGRESS && PROGRESS.status === "running") {
      done = Math.max(done, Object.values(PROGRESS.accounts).reduce((s, a) => s + (a.done || 0), 0));
    }
    $("#meterNum").textContent = done;
    $("#meterTotal").textContent = target || "–";
    $("#meterFill").style.width = target ? Math.min(100, (done / target) * 100) + "%" : "0%";
    let sub = TEAM ? "No scan imported yet" : "No scan yet — run  python -m scout run";
    if (PROGRESS && PROGRESS.status === "running") {
      const c = PROGRESS.current || {};
      sub = `Scanning… ${PROGRESS.stage}${c.handle ? " · @" + c.handle : ""}${c.detail ? " · " + c.detail : ""}`;
    } else if (st) {
      sub = `${st.accounts_complete}/${st.accounts} accounts complete · ${st.videos} videos · ${st.transcribed} transcribed · ${st.ideas} ideas`;
      if (REPORT && REPORT.imported_at) sub += ` · imported ${new Date(REPORT.imported_at).toLocaleDateString()}`;
    }
    $("#meterSub").textContent = sub;
  }

  // ================================================================ theater
  const Theater = {
    mode: "replay", playing: true, speed: 1, idx: 0, timer: null, typeTimer: null, current: null, userPicked: false, muted: true,

    queue() { return REPORT ? REPORT.posts : []; },

    setMode(m) {
      this.mode = m;
      $("#modeLive").classList.toggle("on", m === "live");
      $("#modeReplay").classList.toggle("on", m === "replay");
      clearTimeout(this.timer);
      if (m === "replay") this.step(0);
      else this.showLive();
    },

    step(delta) {
      const q = this.queue();
      if (!q.length) return this.idle();
      this.idx = (this.idx + delta + q.length) % q.length;
      const p = q[this.idx];
      const prev = this.current;
      this.show(normalize(p));
      if (prev && prev.handle !== p.handle && delta > 0) confetti(S.accounts[prev.handle]?.color);
      this.schedule();
    },

    schedule() {
      clearTimeout(this.timer);
      if (this.mode !== "replay" || !this.playing) return;
      const p = this.current;
      const dur = (p && p.video ? 9000 : 6500) / this.speed;
      this.timer = setTimeout(() => this.step(1), dur);
    },

    idle() {
      if (TEAM) {
        $("#nowLabel").innerHTML = TEAM.canImport
          ? `No scan imported yet. <button class="big" id="startScan" style="margin-left:10px">Import scan ⬆</button>`
          : "No scan imported yet. Results appear here as soon as a teammate imports one.";
        const b = $("#startScan");
        if (b) b.onclick = TEAM.openImport;
        $("#oneliner").textContent = "Once a scan is imported, every post plays here one after another: the video, its transcript, the hook and what GSC can borrow.";
        return;
      }
      $("#nowLabel").innerHTML = SERVED
        ? `Nothing scanned yet. <button class="big" id="startScan" style="margin-left:10px">Start scan ▶</button>`
        : "Nothing scanned yet — run <code>python -m scout run</code>";
      const b = $("#startScan");
      if (b) b.onclick = startScan;
    },

    showLive() {
      const cur = PROGRESS && PROGRESS.current;
      const id = cur && cur.handle && cur.shortcode ? `${cur.handle}/${cur.shortcode}` : null;
      const latest = id && S.live[id] ? S.live[id] : Object.values(S.live).sort((a, b) => b.seq - a.seq)[0];
      if (!latest) {
        if (PROGRESS && PROGRESS.status === "running") {
          $("#nowLabel").innerHTML = `<span class="dot"></span>${esc(PROGRESS.stage)} ${cur && cur.handle ? "@" + esc(cur.handle) : ""}`;
        } else this.idle();
        return;
      }
      const full = S.posts[latest.id];
      const merged = full ? { ...normalize(full), ...pickDefined(latest) } : latest;
      if (!this.current || this.current.id !== merged.id || this.current._sig !== sig(merged)) this.show(merged);
      const running = PROGRESS && PROGRESS.status === "running";
      $("#nowLabel").innerHTML = `${running ? '<span class="dot"></span>' : ""}${running ? esc(PROGRESS.stage) : "Scan finished"} · @${esc(merged.handle)} · post ${merged.i || "?"}/${merged.n || "?"}`;
    },

    show(p) {
      const prevId = this.current && this.current.id;
      this.current = { ...p, _sig: sig(p) };
      const acc = S.accounts[p.handle] || { name: p.handle, color: "#ff5a1f", group_label: "" };
      document.documentElement.style.setProperty("--c", acc.color);
      $("#phone").style.setProperty("--c", acc.color);
      if (this.mode === "replay") {
        const q = this.queue();
        $("#nowLabel").innerHTML = `↻ Replay · post ${this.idx + 1} of ${q.length}`;
      }
      if (prevId !== p.id) this.renderMedia(p);
      $("#who").innerHTML = `<span style="color:${acc.color}">@${esc(p.handle)}</span><span class="tag" style="--c:${acc.color}">${esc(acc.group_label || "")}</span>`;
      const a = p.analysis || {};
      $("#burst").innerHTML = a.emoji ? `<span>${esc(a.emoji)}</span>` : "";
      $("#oneliner").textContent = a.one_liner || (p.analysis ? "" : "Studying this post…");
      const hot = p.perf != null && p.perf >= 1.5;
      $("#statrow").innerHTML = [
        `<div class="stat"><b>${num(p.likes)}</b>likes</div>`,
        p.views ? `<div class="stat"><b>${num(p.views)}</b>views</div>` : "",
        `<div class="stat ${hot ? "fire" : ""}"><b>${xfmt(p.perf)}${hot ? " 🔥" : ""}</b>vs usual</div>`,
        `<div class="stat"><b>${esc(p.kind || "")}</b>type</div>`,
        p.date ? `<div class="stat"><b>${esc(p.date.slice(0, 10))}</b>posted</div>` : "",
      ].join("");
      $("#hook").textContent = (a.hook && a.hook.text) || "…";
      const chips = [];
      if (a.format_label) chips.push(`<span class="chip">🎞️ ${esc(a.format_label)}</span>`);
      if (a.content_pillar) chips.push(`<span class="chip" style="background:${PILLAR_COLORS[a.content_pillar]};color:#111;border:0">${esc(a.content_pillar)}</span>`);
      if (a.hook && a.hook.type) chips.push(`<span class="chip">🪝 ${esc(a.hook.type)} · ${a.hook.strength ?? "?"}/10</span>`);
      (a.tone || []).slice(0, 3).forEach((t) => chips.push(`<span class="chip">${esc(t)}</span>`));
      $("#chips").innerHTML = chips.join("");
      $("#takeaway").innerHTML = a.gsc_takeaway
        ? `<b>For GSC:</b> ${esc(a.gsc_takeaway)} <span class="fit" title="GSC fit ${a.gsc_fit}/10">${fitBar(a.gsc_fit)}</span>`
        : "";
      if (prevId !== p.id || this.current.transcriptShown !== p.transcript) this.type(p.transcript);
    },

    type(text) {
      clearInterval(this.typeTimer);
      const box = $("#transcript");
      this.current.transcriptShown = text;
      if (!text) { box.innerHTML = `<span style="color:var(--muted)">${this.current.is_video ? "No speech (music / text-only video)" : "Not a video — Scout reads the caption and images instead."}</span>`; return; }
      let i = 0;
      const stepSize = Math.max(2, Math.ceil(text.length / (90 / this.speed)));
      this.typeTimer = setInterval(() => {
        i += stepSize;
        box.innerHTML = esc(text.slice(0, i)) + (i < text.length ? '<span class="caret">&nbsp;</span>' : "");
        box.scrollTop = box.scrollHeight;
        if (i >= text.length) clearInterval(this.typeTimer);
      }, 30);
    },

    renderMedia(p) {
      const scr = $("#phoneScreen");
      clearInterval(this.slideTimer);
      if (p.video) {
        scr.innerHTML = `<video src="${media(p.video)}" ${p.thumb ? `poster="${media(p.thumb)}"` : ""} autoplay loop playsinline ${this.muted ? "muted" : ""}></video>`;
        const v = $("video", scr);
        v.playbackRate = Math.min(this.speed, 2);
        v.play().catch(() => {});
      } else if (p.slides && p.slides.length > 1) {
        let k = 0;
        const draw = () => {
          const s = p.slides[k];
          scr.innerHTML = (s.type === "video"
            ? `<video src="${media(s.src)}" autoplay muted loop playsinline></video>`
            : `<img src="${media(s.src)}" alt="">`) +
            `<div class="slide-dots">${p.slides.map((_, j) => `<i class="${j === k ? "on" : ""}"></i>`).join("")}</div>`;
          k = (k + 1) % p.slides.length;
        };
        draw();
        this.slideTimer = setInterval(draw, 1800 / this.speed);
      } else if (p.thumb) {
        scr.innerHTML = `<img src="${media(p.thumb)}" alt="">`;
      } else scr.innerHTML = `<div class="placeholder">📱</div>`;
    },
  };

  function sig(p) { return [p.id, !!p.analysis, (p.transcript || "").length].join("|"); }
  function pickDefined(o) { const r = {}; Object.entries(o).forEach(([k, v]) => { if (v != null && v !== "") r[k] = v; }); return r; }
  function fitBar(n) { let s = ""; for (let i = 1; i <= 10; i++) s += `<i class="${i <= (n || 0) ? "on" : ""}"></i>`; return s; }

  function normalize(p) {
    return {
      id: p.id, handle: p.handle, shortcode: p.shortcode, kind: p.kind, date: p.date, is_video: p.is_video,
      thumb: p.media && p.media.thumb, video: p.media && p.media.video, slides: (p.media && p.media.slides) || [],
      likes: p.likes, views: p.views, perf: p.metrics && p.metrics.perf_multiplier,
      transcript: p.transcript && p.transcript.text, analysis: p.analysis,
    };
  }

  // Build lightweight post objects from live events, so the theater can show a
  // post the moment it's downloaded - before the report is rebuilt.
  function ingestEvents(events) {
    const feed = $("#feed");
    const firstLoad = S.lastSeq === 0;
    events.filter((e) => e.seq > S.lastSeq).forEach((e) => {
      S.lastSeq = Math.max(S.lastSeq, e.seq);
      const id = e.handle && e.shortcode ? `${e.handle}/${e.shortcode}` : null;
      if (id) {
        const lp = (S.live[id] = S.live[id] || { id, handle: e.handle, shortcode: e.shortcode });
        lp.seq = e.seq;
        if (e.kind === "post_fetched") Object.assign(lp, { thumb: e.thumb, video: e.video, likes: e.likes, perf: e.perf, kind: e.post_kind, i: e.i, n: e.n, is_video: !!e.video });
        if (e.kind === "transcribed") lp.transcript = e.text;
        if (e.kind === "analyzed") lp.analysis = { emoji: e.emoji, one_liner: e.one_liner, hook: { text: e.hook, type: e.hook_type, strength: e.hook_strength }, format_label: e.format, content_pillar: e.pillar, gsc_takeaway: e.takeaway, gsc_fit: e.fit };
      }
      const li = feedItem(e);
      if (li) {
        feed.prepend(li);
        while (feed.children.length > 80) feed.lastChild.remove();
      }
      if (e.kind === "account_done" && !firstLoad) confetti(S.accounts[e.handle]?.color);
      if (e.kind === "ideas_ready" && !firstLoad) confetti();
    });
    if (Theater.mode === "live") Theater.showLive();
  }

  function feedItem(e) {
    const acc = S.accounts[e.handle] || {};
    const c = acc.color || "#bba99c";
    const at = e.handle ? `@${esc(e.handle)}` : "";
    let html = null;
    switch (e.kind) {
      case "run_started": html = `🚀 Scan started · ${e.accounts} accounts<small>${esc(e.mode)}</small>`; break;
      case "profile": html = `👋 Opened ${at}<small>${num(e.followers)} followers</small>`; break;
      case "post_fetched": html = `📥 ${at} post ${e.i}/${e.n}<small>${num(e.likes)} likes · ${xfmt(e.perf)} vs usual</small>`; break;
      case "transcribed": html = `🎙️ Transcribed ${at}<small>“${esc((e.text || "").slice(0, 80))}${(e.text || "").length > 80 ? "…" : ""}”</small>`; break;
      case "analyzed": html = `${esc(e.emoji || "🧠")} ${esc(e.one_liner || "Analysed")}<small>${at} · ${esc(e.format || "")}</small>`; break;
      case "account_summary": html = `📘 Playbook for ${at}<small>${esc(e.steal_this || "")}</small>`; break;
      case "account_done": html = `🎉 Finished ${at} · ${e.n} posts`; break;
      case "account_failed": html = `⚠️ ${at} failed<small>${esc(e.error)}</small>`; break;
      case "step_failed": html = `⚠️ ${esc(e.step)} failed ${at}<small>${esc((e.error || "").slice(0, 120))}</small>`; break;
      case "ideas_ready": html = `💡 ${e.n} ideas ready for GSC!`; break;
      default: return null;
    }
    const li = document.createElement("li");
    li.style.setProperty("--c", c);
    li.innerHTML = html;
    return li;
  }

  function renderRail() {
    const rail = $("#rail");
    const accs = REPORT ? REPORT.accounts : [];
    if (!accs.length && !(PROGRESS && PROGRESS.accounts)) { rail.innerHTML = ""; return; }
    const list = accs.length ? accs : Object.keys(PROGRESS.accounts).map((h) => ({ handle: h, name: h, color: "#ff5a1f", group_label: "" }));
    let html = "", lastGroup = null;
    const curH = Theater.current && Theater.current.handle;
    list.forEach((a, i) => {
      const ps = PROGRESS && PROGRESS.accounts && PROGRESS.accounts[a.handle];
      const cov = a.coverage || {};
      const total = (ps && ps.total) || cov.target || 15;
      const done = ps && PROGRESS.status === "running" ? ps.done : cov.analyzed ?? (ps ? ps.done : 0);
      const state = (ps && ps.state) || cov.state;
      const pct = Math.round((Math.min(done, total) / total) * 100);
      if (a.group_label !== lastGroup) { html += `<div class="rail-group">${esc(a.group_label)}</div>`; lastGroup = a.group_label; }
      html += `<div class="rail-item ${curH === a.handle ? "active" : ""} ${state === "failed" ? "failed" : ""} ${pct >= 100 ? "done" : ""}" data-h="${esc(a.handle)}" style="--c:${a.color}">
        <div class="ring" style="--p:${pct}" data-i="${i + 1}"></div>
        <div><div class="rail-name">${esc(a.name)}</div><div class="rail-sub">${state === "failed" ? "⚠️ " + esc((ps && ps.error) || cov.error || "failed") : `${done}/${total} posts`}</div></div></div>`;
    });
    rail.innerHTML = html;
    $$(".rail-item", rail).forEach((el) => (el.onclick = () => {
      const q = Theater.queue();
      const j = q.findIndex((p) => p.handle === el.dataset.h);
      if (j >= 0) { Theater.userPicked = true; Theater.setMode("replay"); Theater.idx = j; Theater.step(0); }
    }));
  }

  // ================================================================ ideas
  function ideaRef(idea) {
    const r = idea.primary_reference || {};
    return { ref: r, post: S.posts[r.post_id] };
  }

  function renderIdeas() {
    const box = $("#ideas");
    const ideas = REPORT ? REPORT.ideas.items : [];
    $("#themes").textContent = (REPORT && REPORT.ideas.themes_summary) || "";
    if (!ideas.length) {
      box.innerHTML = `<div class="empty" style="column-span:all"><span class="big-emoji">💡</span>No ideas yet. They appear once Scout has studied the accounts${TEAM ? " and a scan is imported" : SERVED ? "" : " — run <code>python -m scout run</code>"}.</div>`;
      $("#ideaFilters").innerHTML = "";
      return;
    }
    const facets = { pillar: new Set(), format: new Set(), effort: new Set(), predicted_impact: new Set() };
    ideas.forEach((i) => Object.keys(facets).forEach((k) => i[k] && facets[k].add(i[k])));
    const f = S.ideaFilter;
    const starred = ideas.filter((i) => i._stars > 0).length;
    $("#ideaFilters").innerHTML = `<button class="chip ${!Object.keys(f).length ? "on" : ""}" data-k="" data-v="">All ${ideas.length}</button>` +
      (TEAM ? `<button class="chip ${f._short ? "on" : ""}" data-k="_short" data-v="1">⭐ Team shortlist ${starred}</button>` : "") +
      Object.entries(facets).flatMap(([k, set]) => [...set].map((v) =>
        `<button class="chip ${f[k] === v ? "on" : ""}" data-k="${k}" data-v="${esc(v)}">${k === "effort" ? "⏱ " : k === "predicted_impact" ? "📈 " : ""}${esc(v)}</button>`)).join("");
    $$("#ideaFilters .chip").forEach((b) => (b.onclick = () => {
      const k = b.dataset.k;
      if (!k) S.ideaFilter = {}; else if (S.ideaFilter[k] === b.dataset.v) delete S.ideaFilter[k]; else S.ideaFilter[k] = b.dataset.v;
      renderIdeas();
    }));
    const shown = ideas.filter((i) => Object.entries(f).every(([k, v]) => (k === "_short" ? i._stars > 0 : i[k] === v)));
    box.innerHTML = shown.map((idea, n) => ideaCard(idea, ideas.indexOf(idea))).join("");
    $$(".ref", box).forEach((el) => {
      const v = $("video", el);
      if (v) {
        el.onmouseenter = () => v.play().catch(() => {});
        el.onmouseleave = () => v.pause();
      }
      el.onclick = () => openPost(el.dataset.id);
    });
    $$(".mini", box).forEach((el) => (el.onclick = () => openPost(el.dataset.id)));
    $$(".copy", box).forEach((b) => (b.onclick = () => {
      const text = b.parentElement.dataset.text;
      try {
        navigator.clipboard.writeText(text).then(() => toast("Caption copied ✨"), () => selectText(b.parentElement));
      } catch (e) { selectText(b.parentElement); }
    }));
    $$(".starbtn", box).forEach((b) => (b.onclick = () => TEAM && TEAM.star(b.dataset.id)));
  }

  function selectText(node) {
    const r = document.createRange();
    r.selectNodeContents(node);
    const s = getSelection();
    s.removeAllRanges();
    s.addRange(r);
    toast("Press Ctrl/Cmd+C to copy");
  }

  function ideaCard(idea, i) {
    const { ref, post } = ideaRef(idea);
    const acc = post ? S.accounts[post.handle] : null;
    const c = acc ? acc.color : "#ff5a1f";
    const vid = post && post.media && post.media.video;
    const thumb = post && post.media && post.media.thumb;
    const refHtml = post
      ? `<div class="ref" data-id="${esc(post.id)}" style="--c:${c}">
          <div class="ref-tag">🎬 Reference · @${esc(post.handle)}</div>
          ${vid ? `<video src="${media(vid)}" ${thumb ? `poster="${media(thumb)}"` : ""} muted loop playsinline preload="metadata"></video><div class="play">▶</div>` : thumb ? `<img src="${media(thumb)}" alt="">` : ""}
          <div class="ref-x">${xfmt(post.metrics && post.metrics.perf_multiplier)} · ${num(post.views || post.likes)} ${post.views ? "views" : "likes"}</div></div>`
      : `<div class="ref"><div class="ref-tag">Reference missing</div></div>`;
    const others = (idea.other_references || []).map((r) => S.posts[r.post_id]).filter(Boolean);
    const caption = [idea.caption, (idea.hashtags || []).map((h) => (h.startsWith("#") ? h : "#" + h)).join(" ")].filter(Boolean).join("\n\n");
    return `<article class="idea" id="idea-${i}">
      <div class="idea-top">
        <div class="idea-main">
          <div class="idea-emoji">${esc(idea.emoji || "💡")}${TEAM && idea._id ? `<button class="starbtn ${idea._starredByMe ? "on" : ""}" data-id="${esc(idea._id)}" title="Add to the team shortlist">⭐ ${idea._stars || ""}</button>` : ""}</div>
          <h3>${esc(idea.title)}</h3>
          <div class="chips">
            <span class="chip" style="background:${PILLAR_COLORS[idea.pillar] || "#444"};color:#111;border:0">${esc(idea.pillar)}</span>
            <span class="chip">🎞️ ${esc(idea.format)}</span>
            <span class="chip">⏱ ${esc(idea.effort)} effort</span>
            <span class="chip impact-${esc(idea.predicted_impact)}">📈 ${esc(idea.predicted_impact)}</span>
            ${idea.brief ? `<span class="chip">🧪 ${esc(idea.brief)}</span>` : ""}
          </div>
          <div class="label">Hook</div>
          <div class="hookline">${esc(idea.hook)}</div>
          <p>${esc(idea.concept)}</p>
        </div>
        ${refHtml}
      </div>
      ${ref.what_to_borrow ? `<div class="borrow"><b>Borrow from the reference:</b> ${esc(ref.what_to_borrow)}</div>` : ""}
      <details class="more"><summary>Script, shots & caption ↓</summary>
        <div class="more-body">
          <div class="label">Why it fits GSC</div><div>${esc(idea.why_for_gsc)}</div>
          <div class="label">Script beats</div><ol>${(idea.script_beats || []).map((b) => `<li>${esc(b)}</li>`).join("")}</ol>
          <div class="label">Shot list</div><ul>${(idea.shot_list || []).map((b) => `<li>${esc(b)}</li>`).join("")}</ul>
          ${(idea.on_screen_text || []).length ? `<div class="label">On-screen text</div><ul>${idea.on_screen_text.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}
          <div class="label">Caption</div><div class="caption" data-text="${esc(caption)}">${esc(caption)}<button class="copy">Copy</button></div>
          <div class="label">CTA</div><div>${esc(idea.cta)}</div>
          ${idea.series_potential ? `<div class="label">Series potential</div><div>${esc(idea.series_potential)}</div>` : ""}
          ${others.length ? `<div class="label">More references</div><div class="minis">${others.map((p) => `<div class="mini" data-id="${esc(p.id)}" style="--c:${S.accounts[p.handle]?.color}" title="@${esc(p.handle)}">${p.media && p.media.thumb ? `<img src="${media(p.media.thumb)}" alt="">` : ""}</div>`).join("")}</div>` : ""}
        </div>
      </details>
    </article>`;
  }

  async function brewIdeas(ev) {
    ev.preventDefault();
    if (!SERVED && !TEAM) return toast("Open the dashboard with  python -m scout serve  to brew ideas");
    const btn = $("#labForm .big");
    btn.disabled = true;
    const label = btn.textContent;
    const frames = ["Brewing ☕", "Brewing ☕☕", "Brewing ☕☕☕"];
    let f = 0;
    const t = setInterval(() => (btn.textContent = frames[f++ % 3]), 400);
    try {
      let out;
      if (TEAM) {
        out = await TEAM.brew($("#brief").value.trim(), 5);
      } else {
        const r = await fetch("/api/ideas", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ brief: $("#brief").value, n: 5 }) });
        out = await r.json();
        if (!r.ok) throw new Error(out.error || r.status);
        await refreshReport();
      }
      toast(`${out.ideas.length} fresh ideas added ✨`);
      confetti();
      const last = $$(".idea").pop();
      if (last) last.scrollIntoView({ behavior: "smooth", block: "center" });
    } catch (e) {
      const why = { not_granted: "Claude access was declined for this page", rate_limited: "You've hit your Claude usage limit, try again later" }[e.code];
      toast("Couldn't brew ideas: " + (why || e.message || e.code));
    }
    clearInterval(t);
    btn.textContent = label;
    btn.disabled = false;
  }

  function surprise() {
    const cards = $$(".idea");
    if (!cards.length) return;
    let n = 0;
    const spins = 12 + Math.floor(Math.random() * 6);
    const tick = () => {
      cards.forEach((c) => c.classList.remove("spot"));
      const c = cards[Math.floor(Math.random() * cards.length)];
      c.classList.add("spot");
      if (++n < spins) setTimeout(tick, 60 + n * 18);
      else { c.scrollIntoView({ behavior: "smooth", block: "center" }); confetti(); }
    };
    tick();
  }

  // ================================================================ GSC + brands
  function mixBar(mix) {
    if (!mix || !mix.length) return "";
    const total = mix.reduce((s, m) => s + (m.share_pct || 0), 0) || 1;
    return `<div class="mix">${mix.map((m) => `<span style="width:${(m.share_pct / total) * 100}%;background:${PILLAR_COLORS[m.pillar] || "#888"}" title="${esc(m.pillar)} ${m.share_pct}%">${m.share_pct >= 12 ? esc(m.pillar) : ""}</span>`).join("")}</div>
      <div class="legend">${mix.map((m) => `<span><i style="background:${PILLAR_COLORS[m.pillar]}"></i>${esc(m.pillar)} ${m.share_pct}%</span>`).join("")}</div>`;
  }
  const ul = (arr) => `<ul>${(arr || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;

  function tiles(ids) {
    return `<div class="posts">${ids.map((id) => {
      const p = S.posts[id];
      if (!p) return "";
      const a = p.analysis || {};
      const c = S.accounts[p.handle]?.color;
      const icon = p.kind === "carousel" ? "🗂️" : p.is_video ? "🎬" : "🖼️";
      return `<div class="tile ${p.media && p.media.thumb ? "" : "noimg"}" data-id="${esc(p.id)}" style="--c:${c}">
        ${p.media && p.media.thumb ? `<img loading="lazy" src="${media(p.media.thumb)}" alt="">` : "no preview"}
        <div class="t-top"><span>${icon}</span><span class="pill-x ${p.metrics && p.metrics.perf_multiplier >= 1.5 ? "hot" : ""}">${xfmt(p.metrics && p.metrics.perf_multiplier)}</span></div>
        <div class="t-bot"><span class="t-emoji">${esc(a.emoji || "")}</span> ${esc(a.one_liner || (p.caption || "").slice(0, 70))}</div></div>`;
    }).join("")}</div>`;
  }
  function bindTiles(root) { $$(".tile", root).forEach((t) => (t.onclick = () => openPost(t.dataset.id))); }

  function renderGSC() {
    const box = $("#gsc");
    const g = REPORT && REPORT.accounts.find((a) => a.group === "home");
    if (!g || !g.post_ids.length) { box.innerHTML = `<div class="empty"><span class="big-emoji">☕</span>Scout starts with @getsmartcaffeine to learn what GSC posts today. Nothing fetched yet.</div>`; return; }
    const s = g.summary || {};
    const pr = g.profile || {};
    box.innerHTML = `
      <div class="hero">
        <div class="card"><div class="idea-emoji">${esc(s.vibe_emoji || "☕")}</div><h2>What GSC posts today</h2><p>${esc(s.what_gsc_posts_now || "Analysis pending — add an ANTHROPIC_API_KEY and re-run.")}</p>
          ${s.voice ? `<div class="label">Voice</div><div>${esc(s.voice)}</div>` : ""}
          ${s.posting_cadence ? `<div class="label">Cadence</div><div>${esc(s.posting_cadence)}</div>` : ""}</div>
        <div class="card"><div class="label">@${esc(g.handle)}</div><h2>${num(pr.followers)} followers</h2><p>${esc(pr.biography || "")}</p>
          ${s.content_mix ? `<div class="label">Content mix</div>${mixBar(s.content_mix)}` : ""}
          ${(s.current_formats || []).length ? `<div class="label">Formats used</div><div class="chips">${s.current_formats.map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</div>` : ""}</div>
      </div>
      <div class="lists">
        <div class="card"><h3>💪 Strengths</h3>${ul(s.strengths)}</div>
        <div class="card"><h3>🕳️ Gaps</h3>${ul(s.gaps)}</div>
        <div class="card"><h3>🚀 Opportunities</h3>${ul(s.opportunities)}</div>
      </div>
      ${s.best_post_id ? `<div class="card" style="margin-bottom:16px"><div class="label">Best recent post</div>${esc(s.best_post_why || "")} <a href="#" data-open="${esc(s.best_post_id)}">open ↗</a></div>` : ""}
      <h2 style="margin:6px 0 12px">Latest ${g.post_ids.length} posts</h2>${tiles(g.post_ids)}`;
    bindTiles(box);
    $$("[data-open]", box).forEach((a) => (a.onclick = (e) => { e.preventDefault(); openPost(a.dataset.open); }));
  }

  function renderBrands() {
    const pick = $("#brandPick");
    const accs = REPORT ? REPORT.accounts : [];
    if (!accs.length) { pick.innerHTML = ""; $("#brandView").innerHTML = `<div class="empty"><span class="big-emoji">🔍</span>No brands studied yet.</div>`; return; }
    if (!S.brand || !S.accounts[S.brand]) S.brand = (accs.find((a) => a.group !== "home" && a.post_ids.length) || accs[0]).handle;
    pick.innerHTML = accs.map((a) => `<button class="chip ${a.handle === S.brand ? "on" : ""}" style="--c:${a.color}" data-h="${esc(a.handle)}">${esc(a.summary?.vibe_emoji || "•")} ${esc(a.name)} <small>${a.coverage.analyzed}/${a.coverage.target}</small></button>`).join("");
    $$(".chip", pick).forEach((b) => (b.onclick = () => { S.brand = b.dataset.h; renderBrands(); }));
    const a = S.accounts[S.brand];
    const s = a.summary || {};
    const pr = a.profile || {};
    $("#brandView").innerHTML = `
      <div class="hero">
        <div class="card" style="border-color:${a.color}"><div class="label" style="color:${a.color}">${esc(a.group_label)}</div><h2>${esc(s.vibe_emoji || "")} ${esc(a.name)}</h2>
          <p>${esc(s.positioning || pr.biography || "")}</p>
          ${s.steal_this ? `<div class="steal">${esc(s.steal_this)}</div>` : ""}
          ${s.avoid ? `<div class="label">Avoid</div><div>${esc(s.avoid)}</div>` : ""}</div>
        <div class="card"><div class="label">@${esc(a.handle)} · <a href="https://www.instagram.com/${esc(a.handle)}/" target="_blank" rel="noopener">Instagram ↗</a></div>
          <h2>${num(pr.followers)} followers</h2>
          ${s.voice ? `<div class="label">Voice</div><div>${esc(s.voice)}</div>` : ""}
          ${s.posting_cadence ? `<div class="label">Cadence</div><div>${esc(s.posting_cadence)}</div>` : ""}
          ${s.content_mix ? `<div class="label">Content mix</div>${mixBar(s.content_mix)}` : ""}</div>
      </div>
      ${s.positioning ? `<div class="lists">
        <div class="card"><h3>🎞️ Signature formats</h3>${ul(s.signature_formats)}</div>
        <div class="card"><h3>🪝 Hooks that work</h3>${ul(s.hooks_that_work)}</div>
        <div class="card"><h3>☕ Lessons for GSC</h3>${ul(s.lessons_for_gsc)}</div></div>` : ""}
      ${a.coverage.error ? `<div class="card" style="border-color:var(--pink);margin-bottom:16px">⚠️ ${esc(a.coverage.error)}</div>` : ""}
      <h2 style="margin:6px 0 12px">Latest ${a.post_ids.length} posts</h2>${tiles(a.post_ids)}`;
    bindTiles($("#brandView"));
  }

  // ================================================================ leaderboard
  function renderLeader() {
    const box = $("#leader");
    const posts = REPORT ? REPORT.posts.filter((p) => p.group !== "home" && p.metrics && p.metrics.perf_multiplier != null) : [];
    if (!posts.length) { box.innerHTML = `<div class="empty"><span class="big-emoji">🏆</span>The leaderboard fills up as posts are studied.</div>`; return; }
    const top = [...posts].sort((a, b) => b.metrics.perf_multiplier - a.metrics.perf_multiplier).slice(0, 15);
    const hooks = posts.filter((p) => p.analysis && p.analysis.hook).sort((a, b) => (b.analysis.hook.strength || 0) - (a.analysis.hook.strength || 0)).slice(0, 10);
    const byFmt = {};
    posts.filter((p) => p.analysis).forEach((p) => {
      const k = p.analysis.format;
      (byFmt[k] = byFmt[k] || []).push(p.metrics.perf_multiplier);
    });
    const fmtRows = Object.entries(byFmt).map(([k, v]) => [k, v.reduce((s, x) => s + x, 0) / v.length, v.length]).sort((a, b) => b[1] - a[1]);
    const maxF = Math.max(...fmtRows.map((r) => r[1]), 1);
    const colors = ["#ff5a1f", "#ff3d8b", "#7b5cff", "#3d8bff", "#12d6b0", "#ffd23f"];
    const pillars = Object.keys(PILLAR_COLORS);
    const accs = REPORT.accounts.filter((a) => a.group !== "home" && a.post_ids.length);
    const heatRows = accs.map((a) => {
      const ps = a.post_ids.map((id) => S.posts[id]).filter((p) => p && p.analysis);
      const counts = pillars.map((pl) => ps.filter((p) => p.analysis.content_pillar === pl).length);
      return `<tr><th style="color:${a.color}">${esc(a.name)}</th>${counts.map((n, j) => `<td style="background:${n ? PILLAR_COLORS[pillars[j]] : "transparent"};opacity:${n ? 0.35 + Math.min(n / 8, 1) * 0.65 : 1};color:${n ? "#111" : "var(--muted)"}">${n || "·"}</td>`).join("")}</tr>`;
    }).join("");
    box.innerHTML = `<div class="lb-grid">
      <div class="card"><h2>🔥 Top performers</h2><p class="sub">Engagement vs each account's own median — fair across big and small brands.</p>
        ${top.map((p, i) => `<div class="lb-row" data-id="${esc(p.id)}"><div class="lb-rank">${["🥇", "🥈", "🥉"][i] || i + 1}</div>
          ${p.media && p.media.thumb ? `<img src="${media(p.media.thumb)}" alt="">` : "<div></div>"}
          <div><b style="color:${p.color}">@${esc(p.handle)}</b> ${p.is_video ? "🎬" : ""}<br><small>${esc((p.analysis && p.analysis.one_liner) || (p.caption || "").slice(0, 90))}</small></div>
          <div class="lb-x">${xfmt(p.metrics.perf_multiplier)}</div></div>`).join("")}</div>
      <div class="grid">
        <div class="card"><h2>🎞️ Which formats over-perform?</h2><p class="sub">Average performance multiplier per format.</p><div class="bars">
          ${fmtRows.map(([k, v, n], i) => `<div class="bar-row"><span>${esc(k)} <small style="color:var(--muted)">(${n})</small></span><div class="bar-track"><div class="bar-fill" style="width:${(v / maxF) * 100}%;background:${colors[i % colors.length]}"></div></div><b class="pill-x">${xfmt(v)}</b></div>`).join("")}</div></div>
        <div class="card"><h2>🪝 Strongest hooks</h2>${hooks.map((p) => `<div class="lb-row" data-id="${esc(p.id)}" style="grid-template-columns:1fr auto"><div>“${esc(p.analysis.hook.text)}”<br><small style="color:${p.color}">@${esc(p.handle)} · ${esc(p.analysis.hook.type)}</small></div><b class="pill-x">${p.analysis.hook.strength}/10</b></div>`).join("")}</div>
      </div></div>
      <div class="card" style="margin-top:16px;overflow:auto"><h2>🧭 Content pillars by brand</h2><p class="sub">How many of each brand's latest posts fall into each pillar.</p>
        <table class="heat"><tr><th></th>${pillars.map((p) => `<th>${esc(p)}</th>`).join("")}</tr>${heatRows}</table></div>`;
    $$(".lb-row", box).forEach((r) => (r.onclick = () => openPost(r.dataset.id)));
  }

  // ================================================================ coverage
  function renderCoverage() {
    const box = $("#coverage");
    if (!REPORT) { box.innerHTML = `<div class="empty"><span class="big-emoji">✅</span>Coverage appears after the first scan.</div>`; return; }
    const st = REPORT.stats;
    const target = REPORT.accounts.length * REPORT.limit;
    box.innerHTML = `<div class="cov-summary">
        <div class="card"><b>${st.accounts_complete}/${st.accounts}</b>accounts fully studied</div>
        <div class="card"><b>${st.analyzed}/${target}</b>posts analysed</div>
        <div class="card"><b>${st.videos}</b>videos saved</div>
        <div class="card"><b>${st.transcribed}</b>videos transcribed</div>
        <div class="card"><b>${st.watched ?? 0}/${st.videos}</b>videos watched start to finish</div>
        <div class="card"><b>${st.ideas}</b>ideas</div></div>
      <div class="card" style="overflow:auto"><table class="cov"><tr><th>Account</th><th>Group</th><th>Posts</th><th>Videos</th><th>Transcribed</th><th>Fully watched</th><th>Analysed</th><th>Status</th></tr>
      ${REPORT.accounts.map((a) => {
        const c = a.coverage;
        const full = c.analyzed >= c.target;
        const cls = c.state === "failed" ? "bad" : full ? "ok" : "warn";
        const status = c.state === "failed" ? "⚠️ " + (c.error || "failed") : full ? "✓ complete" : c.error || c.state;
        return `<tr><td><b style="color:${a.color}">@${esc(a.handle)}</b></td><td>${esc(a.group_label)}</td><td>${c.fetched}/${c.target}</td><td>${c.videos}</td><td>${c.transcribed}/${c.videos}</td><td class="${(c.watched ?? 0) >= c.videos ? "ok" : "warn"}">${c.watched ?? 0}/${c.videos}</td><td class="${cls}">${c.analyzed}/${c.target}</td><td class="${cls}">${esc(status)}</td></tr>`;
      }).join("")}</table>
      <p class="sub" style="margin-top:12px">Retry anything incomplete with <code>python -m scout run --only handle1 handle2</code> — finished posts are cached and skipped.</p></div>`;
  }

  // ================================================================ post modal
  function openPost(id) {
    const p = S.posts[id];
    if (!p) return toast("That post isn't in the dataset");
    const a = p.analysis || {};
    const acc = S.accounts[p.handle] || {};
    const slides = (p.media && p.media.slides) || [];
    const mediaHtml = (k) => {
      if (slides.length) {
        const s = slides[k];
        return s.type === "video" ? `<video src="${media(s.src)}" controls autoplay playsinline></video>` : `<img src="${media(s.src)}" alt="">`;
      }
      if (p.media && p.media.video) return `<video src="${media(p.media.video)}" poster="${media(p.media.thumb)}" controls autoplay playsinline></video>`;
      if (p.media && p.media.thumb) return `<img src="${media(p.media.thumb)}" alt="">` + (p.media.had_video ? `<a class="watch" href="${esc(igUrl(p.url))}" target="_blank" rel="noopener">▶ Watch on Instagram</a>` : "");
      return `<div class="placeholder" style="display:grid;place-items:center;height:100%">📱</div>`;
    };
    const t = p.transcript || {};
    const frames = ((p.media && p.media.frames) || []).filter((f) => media(f.src));
    const scenes = Array.isArray(a.scene_by_scene) ? a.scene_by_scene : [];
    const w0 = ((p.media && p.media.watch) || [])[0];
    const watchNote = w0 ? `${w0.duration}s · ${w0.frames ? w0.frames.length : w0.n_frames || "?"} frames` : "of it";
    const comments = (p.top_comments || []).filter((c) => c && c.text).slice(0, 5);
    $("#modalBody").innerHTML = `<div class="pm">
      <div><div class="pm-media" id="pmMedia" style="border:3px solid ${acc.color}">${mediaHtml(0)}</div>
        ${slides.length > 1 ? `<div class="chips" style="justify-content:center"><button class="chip" id="pmPrev">◀</button><span class="chip" id="pmIdx">1/${slides.length}</span><button class="chip" id="pmNext">▶</button></div>` : ""}
        <p style="text-align:center"><a href="${esc(igUrl(p.url))}" target="_blank" rel="noopener">Open on Instagram ↗</a></p></div>
      <div>
        <div class="who"><span style="color:${acc.color}">@${esc(p.handle)}</span><span class="tag" style="--c:${acc.color}">${esc(p.kind)}</span></div>
        <h3 style="margin:8px 0">${esc(a.emoji || "")} ${esc(a.one_liner || "")}</h3>
        <div class="statrow"><div class="stat"><b>${num(p.likes)}</b>likes</div><div class="stat"><b>${num(p.comments)}</b>comments</div>${p.views ? `<div class="stat"><b>${num(p.views)}</b>views</div>` : ""}<div class="stat"><b>${xfmt(p.metrics && p.metrics.perf_multiplier)}</b>vs usual</div><div class="stat"><b>${esc((p.date || "").slice(0, 10))}</b>posted</div></div>
        ${scenes.length ? `<div class="label">Scene by scene · Claude watched all ${esc(watchNote)}</div><ol class="scenes">${scenes.map((sc) => `<li><button class="seek" data-t="${Number(sc.t) || 0}">${(Number(sc.t) || 0).toFixed(1)}s</button> ${esc(sc.visual)}${sc.on_screen_text ? ` <em>“${esc(sc.on_screen_text)}”</em>` : ""}${sc.audio ? ` <small>🔊 ${esc(sc.audio)}</small>` : ""}</li>`).join("")}</ol>` : ""}
        ${frames.length ? `<div class="label">Every frame Claude saw (${frames.length})</div><div class="frames">${frames.map((f) => `<button class="frame" data-t="${Number(f.t) || 0}"><img src="${media(f.src)}" alt=""><span>${Number(f.t) || 0}s</span></button>`).join("")}</div>` : ""}
        ${a.hook ? `<div class="label">Hook · ${esc(a.hook.type)} · ${a.hook.strength}/10</div><div class="hook" style="--c:${acc.color}">${esc(a.hook.text)}</div>` : ""}
        ${a.structure ? `<div class="label">Beats</div><ol class="beats">${a.structure.map((b) => `<li>${esc(b)}</li>`).join("")}</ol>` : ""}
        ${a.format ? `<dl class="kv"><dt>Format</dt><dd>${esc(a.format_label)} (${esc(a.format)})</dd><dt>Pillar</dt><dd>${esc(a.content_pillar)} · ${esc(a.topic)}</dd>
          <dt>Visual style</dt><dd>${esc(a.visual_style)}</dd><dt>On-screen text</dt><dd>${esc(a.on_screen_text)}</dd><dt>Audio</dt><dd>${esc(a.audio)}</dd>
          <dt>Tone</dt><dd>${esc((a.tone || []).join(", "))}</dd><dt>Product role</dt><dd>${esc(a.product_role)}</dd><dt>CTA</dt><dd>${esc(a.cta)}</dd>
          <dt>Why it works</dt><dd>${esc(a.why_it_works)}</dd><dt>Weak spots</dt><dd>${esc(a.weaknesses)}</dd></dl>
          <div class="takeaway"><b>For GSC:</b> ${esc(a.gsc_takeaway)} <span class="fit">${fitBar(a.gsc_fit)}</span></div>` : `<p class="sub">Not analysed yet.</p>`}
        ${p.is_video || slides.some((s) => s.type === "video") ? `<div class="label">Transcript</div><div class="transcript" style="max-height:200px">${esc(t.text || (p.transcript ? "No speech detected" : "Not transcribed yet"))}</div>` : ""}
        <div class="label">Caption</div><div class="caption">${esc(p.caption || "(no caption)")}</div>
        ${comments.length ? `<div class="label">Top comments</div><ul class="comments">${comments.map((c) => `<li>${esc(c.text)} <small>♥ ${num(c.likes)}</small></li>`).join("")}</ul>` : ""}
      </div></div>`;
    $$(".frame, .seek", $("#modalBody")).forEach((b) => (b.onclick = () => {
      const v = $("#pmMedia video");
      if (v) { v.currentTime = Number(b.dataset.t); v.play().catch(() => {}); }
    }));
    $("#modal").hidden = false;
    let k = 0;
    const go = (d) => { k = (k + d + slides.length) % slides.length; $("#pmMedia").innerHTML = mediaHtml(k); $("#pmIdx").textContent = `${k + 1}/${slides.length}`; };
    if ($("#pmPrev")) { $("#pmPrev").onclick = () => go(-1); $("#pmNext").onclick = () => go(1); }
    Theater.wasPlaying = Theater.playing;
    Theater.playing = false;
    clearTimeout(Theater.timer);
    $$("#phoneScreen video").forEach((v) => v.pause());
  }
  function closeModal() {
    $("#modal").hidden = true;
    $("#modalBody").innerHTML = "";
    Theater.playing = Theater.wasPlaying !== false;
    $$("#phoneScreen video").forEach((v) => v.play().catch(() => {}));
    Theater.schedule();
  }

  // ================================================================ fun
  const confettiCanvas = $("#confetti");
  let parts = [], raf = null;
  function confetti(color) {
    const ctx = confettiCanvas.getContext("2d");
    confettiCanvas.width = innerWidth;
    confettiCanvas.height = innerHeight;
    const palette = [color || "#ff5a1f", "#ffd23f", "#12d6b0", "#ff3d8b", "#7b5cff", "#3d8bff"];
    for (let i = 0; i < 140; i++) {
      parts.push({ x: innerWidth / 2 + (Math.random() - 0.5) * 200, y: innerHeight / 3, vx: (Math.random() - 0.5) * 14, vy: Math.random() * -12 - 4,
        s: 5 + Math.random() * 7, r: Math.random() * 6, vr: (Math.random() - 0.5) * 0.4, c: palette[i % palette.length], life: 120 + Math.random() * 60 });
    }
    if (!raf) {
      const tick = () => {
        ctx.clearRect(0, 0, confettiCanvas.width, confettiCanvas.height);
        parts = parts.filter((p) => p.life-- > 0 && p.y < innerHeight + 20);
        parts.forEach((p) => {
          p.vy += 0.35; p.vx *= 0.99; p.x += p.vx; p.y += p.vy; p.r += p.vr;
          ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.r); ctx.fillStyle = p.c; ctx.fillRect(-p.s / 2, -p.s / 4, p.s, p.s / 2); ctx.restore();
        });
        raf = parts.length ? requestAnimationFrame(tick) : null;
      };
      raf = requestAnimationFrame(tick);
    }
  }
  function toast(msg) {
    const t = $("#toast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(() => (t.hidden = true), 3200);
  }
  // ---------------------------------------------------------------- hosted scan controls
  let scanConfirmTimer = null;
  async function refreshStatus() {
    if (!SERVED) return;
    try {
      const st = await getJSON("/api/status");
      $("#servedBar").hidden = false;
      const btn = $("#scanBtn");
      btn.disabled = st.running;
      if (st.running) { btn.textContent = "⏳ Scanning…"; btn.classList.remove("confirm"); }
      else if (!btn.classList.contains("confirm")) btn.textContent = "▶ Scan now";
      const bits = [];
      if (st.last_scan) bits.push("Last scan " + new Date(st.last_scan * 1000).toLocaleString());
      if (st.schedule_days) bits.push(`auto-scan every ${st.schedule_days} day${st.schedule_days == 1 ? "" : "s"}`);
      const missing = Object.entries(st.keys || {}).filter(([k, v]) => !v && (k !== "apify" || st.fetcher === "apify")).map(([k]) => k);
      if (missing.length) bits.push("⚠️ missing key: " + missing.join(", "));
      $("#scanInfo").textContent = bits.join(" · ");
    } catch (e) { /* offline */ }
  }
  function onScanClick() {
    const btn = $("#scanBtn");
    if (!btn.classList.contains("confirm")) {
      btn.classList.add("confirm");
      btn.textContent = "Click again to start a full scan (takes a few hours)";
      clearTimeout(scanConfirmTimer);
      scanConfirmTimer = setTimeout(() => { btn.classList.remove("confirm"); btn.textContent = "▶ Scan now"; }, 5000);
      return;
    }
    clearTimeout(scanConfirmTimer);
    btn.classList.remove("confirm");
    startScan().then(refreshStatus);
  }

  async function startScan() {
    try {
      const r = await fetch("/api/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const out = await r.json();
      if (!r.ok) throw new Error(out.error);
      toast("Scan started 🚀");
      Theater.setMode("live");
    } catch (e) { toast("Couldn't start: " + e.message); }
  }

  // ================================================================ wiring
  function renderAll() {
    renderMeter();
    renderRail();
    renderIdeas();
    renderGSC();
    renderBrands();
    renderLeader();
    renderCoverage();
    if (Theater.mode === "replay" && !Theater.current && REPORT && REPORT.posts.length) Theater.step(0);
  }

  $$("#tabs button").forEach((b) => (b.onclick = () => {
    $$("#tabs button").forEach((x) => x.classList.toggle("on", x === b));
    $$(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab-" + b.dataset.tab));
    const onTheater = b.dataset.tab === "theater";
    $$("#phoneScreen video").forEach((v) => (onTheater ? v.play().catch(() => {}) : v.pause()));
  }));
  $("#modeLive").onclick = () => { Theater.userPicked = true; Theater.setMode("live"); };
  $("#modeReplay").onclick = () => { Theater.userPicked = true; Theater.setMode("replay"); };
  $("#playPause").onclick = () => {
    Theater.playing = !Theater.playing;
    $("#playPause").textContent = Theater.playing ? "❚❚" : "▶";
    $$("#phoneScreen video").forEach((v) => (Theater.playing ? v.play().catch(() => {}) : v.pause()));
    Theater.schedule();
  };
  $("#speed").onclick = () => {
    Theater.speed = { 1: 2, 2: 4, 4: 1 }[Theater.speed];
    $("#speed").textContent = Theater.speed + "×";
    $$("#phoneScreen video").forEach((v) => (v.playbackRate = Math.min(Theater.speed, 2)));
    Theater.schedule();
  };
  $("#nextBtn").onclick = () => { if (Theater.mode !== "replay") { Theater.userPicked = true; Theater.setMode("replay"); } else Theater.step(1); };
  $("#unmute").onclick = () => {
    Theater.muted = !Theater.muted;
    $("#unmute").textContent = Theater.muted ? "🔇" : "🔊";
    $$("#phoneScreen video").forEach((v) => (v.muted = Theater.muted));
  };
  $("#labForm").onsubmit = brewIdeas;
  $("#surprise").onclick = surprise;
  $("#modalClose").onclick = closeModal;
  $("#modal").onclick = (e) => { if (e.target.id === "modal") closeModal(); };
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("#modal").hidden) closeModal();
    if (e.target.tagName === "INPUT") return;
    if (e.key === "ArrowRight" && $("#tab-theater").classList.contains("on")) $("#nextBtn").click();
  });

  window.ScoutApp = {
    setReport(rep, note) {
      REPORT = rep;
      index();
      renderAll();
      if (!rep || !rep.posts.length) { Theater.idle(); if (note) $("#nowLabel").textContent = note; }
    },
    teamReady() { if (!REPORT) Theater.idle(); },
    toast, confetti, openPost,
  };
  if (TEAM) {
    $("#modeLive").hidden = true;
    const imp = $("#importBtn");
    if (imp) imp.onclick = () => TEAM.openImport();
  }

  index();
  renderAll();
  if (SERVED) {
    $("#scanBtn").onclick = onScanClick;
    refreshStatus();
    setInterval(refreshStatus, 15000);
  }
  if (TEAM) { Theater.idle(); }
  else if (SERVED) { refreshReport().then(() => { if (!REPORT || !REPORT.posts.length) Theater.idle(); }); pollProgress(); }
  else if (!REPORT || !REPORT.posts.length) Theater.idle();
})();
