/* Team mode: the dashboard hosted on claude.ai.
 *
 * - Scan results live in the artifact's shared database (db) and media in
 *   its asset store, so the whole team sees the same thing.
 * - Whoever runs `python -m scout run` imports the resulting `data` folder
 *   with the "Import scan" button (editors only).
 * - Idea Lab asks Claude in the page (sample); new ideas and the team
 *   shortlist (stars) are saved for everyone.
 *
 * Loaded before app.js; app.js calls into window.SCOUT_TEAM.
 */
(() => {
  "use strict";

  const T = (window.SCOUT_TEAM = {
    ready: false,
    canImport: false,
    canWrite: false,
    me: null,
    brew: null,
    star: null,
    openImport: null,
  });

  const docId = (postId) => postId.replace("/", "~");
  const state = { meta: null, accounts: {}, posts: {}, ideas: {}, stars: {} };
  let db = null, assets = null, sample = null, user = null;
  let renderQueued = false;

  // ------------------------------------------------------------ assemble
  function assemble() {
    if (!state.meta) return null;
    const accounts = (state.meta.account_order || Object.keys(state.accounts))
      .map((h) => state.accounts[h]).filter(Boolean);
    const posts = [];
    accounts.forEach((a) => (a.post_ids || []).forEach((id) => { const p = state.posts[id]; if (p) posts.push(p); }));
    const starsByIdea = {};
    Object.values(state.stars).forEach((s) => {
      (starsByIdea[s.idea] = starsByIdea[s.idea] || []).push(s);
    });
    const items = Object.entries(state.ideas)
      .map(([id, i]) => {
        const st = starsByIdea[id] || [];
        return { ...i, _id: id, _stars: st.length, _starredByMe: !!(T.me && st.some((s) => s.uid === T.me)) };
      })
      .sort((a, b) => (a.source === b.source ? (a.order ?? 0) - (b.order ?? 0) || (a.created_at || 0) - (b.created_at || 0) : a.source === "scan" ? -1 : 1));
    return {
      ...state.meta,
      accounts,
      posts,
      ideas: { themes_summary: state.meta.themes_summary || "", items },
      stats: { ...(state.meta.stats || {}), ideas: items.length },
    };
  }

  function queueRender() {
    if (renderQueued) return;
    renderQueued = true;
    setTimeout(() => {
      renderQueued = false;
      if (window.ScoutApp) window.ScoutApp.setReport(assemble());
    }, 250);
  }

  // ------------------------------------------------------------ subscribe
  function watch(coll, target, keyFn) {
    db.collection(coll).limit(1000).onSnapshot(
      (snap) => {
        snap.docChanges().forEach((ch) => {
          const key = keyFn ? keyFn(ch.doc) : ch.doc.id;
          if (ch.type === "removed") delete target[key];
          else target[key] = ch.doc.data();
        });
        if (!snap.metadata.fromCache) loaded[coll] = true;
        queueRender();
      },
      (e) => window.ScoutApp && window.ScoutApp.toast(`Couldn't load ${coll}: ${e.message || e.code}`),
    );
  }
  const loaded = {};

  async function boot() {
    const [d, a, s, u] = await Promise.all(["db", "assets", "sample", "user"].map((n) => window.claude?.use(n) ?? null));
    db = d; assets = a; sample = s; user = u;
    if (user) {
      try { T.me = await user.id(); } catch (e) { T.me = null; }
      try { T.canWrite = (await user.can("data.write")) !== false; } catch (e) { T.canWrite = true; }
    }
    T.canImport = !!(db && assets);
    T.canBrew = !!(db && sample);
    T.ready = true;
    document.body.classList.toggle("can-import", T.canImport);
    if (!db) {
      window.ScoutApp && window.ScoutApp.setReport(null, "Sign in to claude.ai to see the team's scan results.");
      return;
    }
    db.doc("meta/report").onSnapshot((snap) => {
      state.meta = snap.exists ? snap.data() : null;
      loaded.meta = !snap.metadata.fromCache;
      queueRender();
    });
    watch("accounts", state.accounts);
    watch("posts", state.posts, (doc) => doc.data().id);
    watch("ideas", state.ideas);
    watch("stars", state.stars);
    setTimeout(() => {
      if (!loaded.meta && !state.meta && window.ScoutApp) window.ScoutApp.toast("Still loading the team's data…");
    }, 10000);
    window.ScoutApp && window.ScoutApp.teamReady();
  }

  // ------------------------------------------------------------ stars
  T.star = async (ideaId) => {
    if (!db || !T.me) return window.ScoutApp.toast("Sign in to shortlist ideas");
    const mine = Object.entries(state.stars).find(([, s]) => s.idea === ideaId && s.uid === T.me);
    try {
      if (mine) await db.doc("stars/" + mine[0]).delete();
      else await db.collection("stars").add({ idea: ideaId, uid: T.me, at: Date.now() });
    } catch (e) {
      window.ScoutApp.toast(e.code === "not_granted" || e.code === "permission_denied"
        ? "You have view-only access. Ask the owner for Contributor access to shortlist."
        : "Couldn't save: " + (e.message || e.code));
    }
  };

  // ------------------------------------------------------------ idea lab
  const num = (n) => (n == null ? "n/a" : String(n));
  function digest(p) {
    const a = p.analysis || {};
    const m = p.metrics || {};
    const tag = p.media && p.media.video ? "[VIDEO]" : "[" + String(p.kind || "").toUpperCase() + "]";
    return `${p.id} ${tag} perf=${num(m.perf_multiplier)}x format=${a.format} pillar=${a.content_pillar} hook="${(a.hook && a.hook.text) || ""}" why=${a.why_it_works || ""} takeaway=${a.gsc_takeaway || ""}`;
  }

  T.brew = async (brief, n = 5) => {
    if (!sample) throw new Error("Idea Lab needs you to be signed in to claude.ai");
    const rep = assemble();
    if (!rep || !rep.posts.length) throw new Error("Import a scan first");
    const competitor = rep.posts.filter((p) => p.group !== "home" && p.analysis);
    const videoIds = new Set(competitor.filter((p) => p.media && p.media.video).map((p) => p.id));
    if (!videoIds.size) throw new Error("No analysed competitor videos to reference yet");
    const gsc = rep.accounts.find((a) => a.group === "home");
    const playbooks = rep.accounts.filter((a) => a.group !== "home" && a.summary)
      .map((a) => `@${a.handle}: steal_this=${a.summary.steal_this} | lessons=${(a.summary.lessons_for_gsc || []).join("; ")}`);
    const existing = rep.ideas.items.map((i) => i.title).slice(-60);
    let posts = competitor.map(digest);
    const prompt = () => [
      "You are the creative lead for Get Smart Caffeine's Instagram (@getsmartcaffeine).",
      "GSC AUDIT:", JSON.stringify((gsc && gsc.summary) || {}),
      "BRAND PLAYBOOKS:", ...playbooks,
      "EVERY COMPETITOR POST STUDIED (id, type, performance multiplier vs that brand's median):", ...posts,
      "IDEAS THE TEAM ALREADY HAS (don't repeat):", ...existing,
      `Write ${n} new Instagram post ideas for GSC.` + (brief ? ` BRIEF FROM THE TEAM: ${brief}` : ""),
      "Rules: every idea's primary_reference.post_id MUST be copied exactly from a [VIDEO] line above (never a GSC post). Adapt, don't copy. No medical claims.",
      'Reply with only JSON: {"ideas":[{"title","emoji","format","pillar","hook","concept","script_beats":[],"shot_list":[],"on_screen_text":[],"caption","hashtags":[],"cta","why_for_gsc","primary_reference":{"post_id","what_to_borrow"},"other_references":[{"post_id","what_to_borrow"}],"effort":"low|medium|high","predicted_impact":"solid|strong|breakout","series_potential"}]}',
    ].join("\n");
    let text = prompt();
    while (new Blob([text]).size > 240000 && posts.length > 40) { posts = posts.slice(0, Math.floor(posts.length * 0.8)); text = prompt(); }
    const limits = await sample.limits().catch(() => null);
    const tier = limits && limits.modelTiers && limits.modelTiers.includes && limits.modelTiers.includes("complex") ? "complex" : undefined;
    const out = await sample.json(text, tier ? { modelTier: tier, cache: false } : { cache: false });
    const ideas = (out && Array.isArray(out.ideas) ? out.ideas : []).filter((i) => i && typeof i.title === "string");
    const kept = [];
    ideas.forEach((idea) => {
      const refs = [idea.primary_reference || {}, ...(Array.isArray(idea.other_references) ? idea.other_references : [])]
        .filter((r) => r && rep.posts.some((p) => p.id === r.post_id));
      const vid = refs.find((r) => videoIds.has(r.post_id));
      if (!vid) return;
      kept.push({ ...idea, primary_reference: vid, other_references: refs.filter((r) => r !== vid) });
    });
    if (!kept.length) throw new Error("Claude's ideas didn't cite valid reference videos. Try again.");
    for (const idea of kept) {
      await db.collection("ideas").add({ ...idea, source: "lab", brief: brief || null, created_by: T.me, created_at: Date.now() });
    }
    return { ideas: kept };
  };

  // ------------------------------------------------------------ import
  T.openImport = () => {
    if (!T.canImport) return window.ScoutApp.toast("Only editors of this page can import a scan");
    const dlg = document.getElementById("importDlg");
    dlg.hidden = false;
  };

  function el(id) { return document.getElementById(id); }
  function setStatus(msg, pct) {
    el("impStatus").textContent = msg;
    if (pct != null) el("impFill").style.width = Math.max(0, Math.min(100, pct)) + "%";
  }

  function pickFrames(frames, n = 12) {
    frames = frames || [];
    if (frames.length <= n) return frames;
    const cuts = frames.filter((f) => f.cut);
    const out = new Set(cuts.slice(0, n / 2));
    for (let k = 0; out.size < n && k < n; k++) out.add(frames[Math.round((k * (frames.length - 1)) / (n - 1))]);
    return [...out].sort((a, b) => a.t - b.t);
  }

  async function runImport(fileList) {
    const files = [...fileList];
    const byRel = {};
    files.forEach((f) => {
      const rel = f.webkitRelativePath || f.name;
      const i = rel.indexOf("media/");
      if (i >= 0) byRel["data/" + rel.slice(i)] = f;
    });
    const reportFile = files.find((f) => /(^|\/)report\.json$/.test(f.webkitRelativePath || f.name));
    if (!reportFile) throw new Error("No report.json found. Pick the `data` folder inside the gsc project.");
    const rep = JSON.parse(await reportFile.text());
    if (!rep || !Array.isArray(rep.accounts) || !Array.isArray(rep.posts)) throw new Error("report.json doesn't look like a Scout report");
    const withVideos = el("impVideos").checked;

    // 1. media -> asset store (reuse what earlier imports already uploaded)
    const prior = {};
    Object.values(state.posts).forEach((p) => Object.assign(prior, p._media_map || {}));
    const wanted = new Set();
    rep.posts.forEach((p) => {
      const m = p.media || {};
      if (m.thumb) wanted.add(m.thumb);
      if (withVideos && m.video) wanted.add(m.video);
      (m.slides || []).forEach((s) => { wanted.add(s.type === "video" ? s.poster || s.src : s.src); if (withVideos && s.type === "video") wanted.add(s.src); });
      pickFrames(m.frames).forEach((f) => wanted.add(f.src));
    });
    const map = {};
    const todo = [...wanted].filter((rel) => { if (prior[rel]) { map[rel] = prior[rel]; return false; } return !!byRel[rel]; });
    let done = 0, failed = 0, quotaHit = false;
    const queue = todo.slice();
    async function worker() {
      while (queue.length && !quotaHit) {
        const rel = queue.shift();
        try {
          const r = await assets.upload(byRel[rel]);
          map[rel] = r.id;
        } catch (e) {
          failed++;
          if (e.code === "quota_or_state") quotaHit = true;
          if (e.code === "rate_limited") { queue.push(rel); await new Promise((r) => setTimeout(r, 3000)); }
        }
        done++;
        setStatus(`Uploading media ${done}/${todo.length}…`, (done / Math.max(todo.length, 1)) * 60);
      }
    }
    await Promise.all([worker(), worker(), worker(), worker()]);
    const blob = (rel) => (rel && map[rel] ? "/_blob/" + map[rel] : null);

    // 2. posts
    const keep = new Set();
    for (let i = 0; i < rep.posts.length; i++) {
      const p = rep.posts[i];
      const m = p.media || {};
      const own = {};
      [m.thumb, m.video, ...(m.slides || []).flatMap((s) => [s.src, s.poster]), ...(m.frames || []).map((f) => f.src)].forEach((r) => { if (r && map[r]) own[r] = map[r]; });
      const doc = {
        ...p,
        url: /^https:\/\/www\.instagram\.com\//.test(p.url || "") ? p.url : `https://www.instagram.com/p/${p.shortcode}/`,
        media: {
          thumb: blob(m.thumb),
          video: withVideos ? blob(m.video) : null,
          had_video: !!m.video,
          slides: (m.slides || []).map((s) => (s.type === "video"
            ? (withVideos && map[s.src] ? { type: "video", src: blob(s.src), poster: blob(s.poster) } : { type: "image", src: blob(s.poster || s.src) })
            : { type: "image", src: blob(s.src) })).filter((s) => s.src),
          frames: pickFrames(m.frames).map((f) => ({ t: f.t, src: blob(f.src) })).filter((f) => f.src),
          watch: (m.watch || []).map((w) => (w ? { duration: w.duration, step: w.step, cuts: w.cuts, complete: w.complete, n_frames: (w.frames || []).length } : null)),
        },
        _media_map: own,
      };
      if (!doc.is_video && m.video) doc.is_video = true;
      keep.add(docId(p.id));
      await db.doc("posts/" + docId(p.id)).set(doc);
      setStatus(`Saving posts ${i + 1}/${rep.posts.length}…`, 60 + ((i + 1) / rep.posts.length) * 25);
    }
    for (const [id, p] of Object.entries(state.posts)) {
      if (!keep.has(docId(id))) await db.doc("posts/" + docId(id)).delete();
    }

    // 3. accounts
    for (const a of rep.accounts) {
      await db.doc("accounts/" + a.handle).set({ ...a, profile: a.profile ? { ...a.profile, profile_pic_url: null } : null });
    }
    setStatus("Saving ideas…", 90);

    // 4. ideas from the scan (Idea Lab ideas are kept)
    const scanIdeas = (rep.ideas && rep.ideas.items) || [];
    for (let i = 0; i < scanIdeas.length; i++) {
      const src = scanIdeas[i].brief ? "lab" : "scan";
      await db.doc(`ideas/scan-${i}`).set({ ...scanIdeas[i], source: src, order: i, created_at: Date.now() });
    }
    for (const id of Object.keys(state.ideas)) {
      const k = /^scan-(\d+)$/.exec(id);
      if (k && Number(k[1]) >= scanIdeas.length) await db.doc("ideas/" + id).delete();
    }

    // 5. meta last: viewers switch to the new scan when this lands
    await db.doc("meta/report").set({
      generated_at: rep.generated_at, model: rep.model || null, limit: rep.limit, groups: rep.groups,
      stats: rep.stats, themes_summary: (rep.ideas && rep.ideas.themes_summary) || "",
      account_order: rep.accounts.map((a) => a.handle), imported_at: Date.now(), imported_by: T.me,
      videos_included: withVideos && !quotaHit,
    });
    setStatus(`Done. ${rep.posts.length} posts, ${Object.keys(map).length} media files` +
      (failed ? `, ${failed} uploads failed` : "") + (quotaHit ? ". Storage is full, so some videos link to Instagram instead." : "."), 100);
    return { posts: rep.posts.length, failed, quotaHit };
  }

  function wireImport() {
    const dlg = el("importDlg");
    if (!dlg) return;
    el("impClose").onclick = () => (dlg.hidden = true);
    el("impPick").onclick = () => el("impFolder").click();
    el("impFolder").onchange = async (ev) => {
      const files = ev.target.files;
      if (!files || !files.length) return;
      el("impPick").disabled = true;
      el("impBar").hidden = false;
      try {
        const r = await runImport(files);
        window.ScoutApp.toast(`Imported ${r.posts} posts for the team 🎉`);
        window.ScoutApp.confetti();
      } catch (e) {
        setStatus("Import failed: " + (e.message || e.code), 0);
      }
      el("impPick").disabled = false;
      ev.target.value = "";
    };
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wireImport);
  else wireImport();
  boot().catch((e) => console.error(e));
})();
