"""Runs Scout end to end: account by account, post by post."""
import os
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

from rich.console import Console

from . import accounts as acc_mod
from . import analyze, fetch, paths, report, transcribe
from .progress import Progress, read_json, write_json_atomic

console = Console()


def brand_context():
    notes = paths.BRAND_NOTES.read_text(encoding="utf-8") if paths.BRAND_NOTES.exists() else ""
    gsc = read_json(paths.PROFILES / f"{acc_mod.HOME_BRAND['handle']}.json") or {}
    bits = [notes.strip()]
    if gsc:
        bits.append(f"GSC Instagram bio: {gsc.get('biography')} | followers: {gsc.get('followers')} | "
                    f"link: {gsc.get('external_url')}")
    gsc_sum = read_json(paths.SUMMARIES / f"{acc_mod.HOME_BRAND['handle']}.json")
    if gsc_sum:
        bits.append(f"What GSC posts today: {gsc_sum.get('what_gsc_posts_now')}  Voice: {gsc_sum.get('voice')}")
    return "\n".join(b for b in bits if b) or "Get Smart Caffeine - a smart caffeine brand."


def _save(rec):
    write_json_atomic(paths.post_path(rec["handle"], rec["shortcode"]), rec)


def _merge_cached(rec):
    """Reuse earlier work (media/transcript/analysis) but refresh the live numbers."""
    old = read_json(paths.post_path(rec["handle"], rec["shortcode"]))
    if old:
        for k in ("media", "transcript", "analysis", "errors", "top_comments"):
            if old.get(k) and not rec.get(k) or k in ("media", "transcript", "analysis") and old.get(k):
                rec[k] = old[k]
    return rec


WORKERS = max(1, int(os.environ.get("SCOUT_WORKERS") or 4))
_report_lock = threading.Lock()


def _rebuild(limit):
    with _report_lock:
        report.build(limit, analyze.MODEL)


def run(handles=None, limit=15, redo_analysis=False, skip_ideas=False, n_ideas=18):
    paths.ensure_dirs()
    accounts = [a for a in acc_mod.all_accounts() if not handles or a["handle"] in handles]
    prog = Progress(accounts, limit)
    F = fetch.backend()
    console.rule("[bold magenta]GSC Content Scout")
    console.print(f"Transcription: {'[green]ElevenLabs' if transcribe.enabled() else '[yellow]off (no ELEVENLABS_API_KEY)'}")
    console.print(f"Analysis:      {'[green]' + analyze.MODEL if analyze.enabled() else '[yellow]off (no ANTHROPIC_API_KEY)'}")

    try:
        L, mode = F.make_loader()
    except fetch.FetchError as e:
        console.print(f"[red]{e}")
        prog.finish("failed")
        return
    console.print(f"Instagram:     {mode}\n")
    prog.event("run_started", mode=mode, accounts=len(accounts))

    for idx, acc in enumerate(accounts):
        h = acc["handle"]
        try:
            _run_account(F, L, acc, limit, prog, redo_analysis)
        except fetch.FetchError as e:
            console.print(f"[red]  @{h}: {e}")
            prog.account(h, state="failed", error=str(e))
            prog.event("account_failed", h, error=str(e))
        except Exception as e:  # keep going - one bad account must not stop the run
            traceback.print_exc()
            prog.account(h, state="failed", error=f"{type(e).__name__}: {e}")
            prog.event("account_failed", h, error=str(e))
        report.build(limit, analyze.MODEL)
        if idx < len(accounts) - 1 and F is fetch:  # Apify paces itself
            prog.stage("cooling down", h, detail="short pause so Instagram stays happy")
            fetch.polite_pause()

    if not skip_ideas and analyze.enabled():
        make_ideas(prog, limit, n_ideas)
    rep = report.build(limit, analyze.MODEL)
    failed = [a["handle"] for a in rep["accounts"] if a["coverage"]["state"] == "failed"]
    prog.finish("done" if not failed else "done_with_errors")
    console.rule("[bold green]Done")
    console.print(f"Posts studied: {rep['stats']['analyzed']} / {rep['stats']['posts']}   Ideas: {rep['stats']['ideas']}")
    if failed:
        console.print(f"[red]Accounts that need a retry: {', '.join(failed)}  ->  python -m scout run --only {' '.join(failed)}")


def _run_account(F, L, acc, limit, prog, redo_analysis):
    h = acc["handle"]
    console.print(f"[bold]{acc['name']}[/] [dim]@{h}[/]")
    prog.account(h, state="fetching", done=0)
    prog.stage("opening profile", h)
    profile, info = F.fetch_profile(L, h)
    write_json_atomic(paths.PROFILES / f"{h}.json", info)
    prog.event("profile", h, followers=info["followers"], bio=info["biography"])

    prog.stage("listing latest posts", h)
    posts = F.latest_posts(profile, limit)
    records = [_merge_cached(F.post_record(p, h)) for p in posts]
    analyze.add_metrics(records, info["followers"])
    prog.account(h, state="studying", total=len(records), done=0)
    ctx = brand_context()

    n = len(records)

    def study(i, rec):
        """Transcribe + analyse one post (runs in a worker thread)."""
        sc = rec["shortcode"]
        # --- transcript
        videos = fetch.local_video_files(rec)
        if videos and rec.get("transcript") is None and transcribe.enabled():
            prog.stage("transcribing", h, sc, f"post {i + 1}/{n}")
            try:
                rec["transcript"] = transcribe.transcribe_post(videos)
                rec["errors"].pop("transcript", None)
                prog.event("transcribed", h, sc, text=rec["transcript"]["text"][:600])
            except Exception as e:
                rec["errors"]["transcript"] = str(e)
                prog.event("step_failed", h, sc, step="transcribe", error=str(e))
            _save(rec)
        # --- analysis (cover + every slide + video keyframes + transcript + comments)
        if (redo_analysis or not rec.get("analysis")) and analyze.enabled():
            prog.stage("analyzing", h, sc, f"post {i + 1}/{n}")
            try:
                rec["analysis"] = analyze.analyze_post(rec, acc, info, fetch.analysis_images(rec), ctx)
                rec["errors"].pop("analysis", None)
                a = rec["analysis"]
                prog.event("analyzed", h, sc, emoji=a.get("emoji"), one_liner=a.get("one_liner"),
                           hook=(a.get("hook") or {}).get("text"), hook_type=(a.get("hook") or {}).get("type"),
                           hook_strength=(a.get("hook") or {}).get("strength"), format=a.get("format_label"),
                           pillar=a.get("content_pillar"), takeaway=a.get("gsc_takeaway"), fit=a.get("gsc_fit"))
            except Exception as e:
                rec["errors"]["analysis"] = str(e)
                prog.event("step_failed", h, sc, step="analyze", error=str(e))
            _save(rec)
        flag = "🎬" if rec["is_video"] else ("🖼️" if rec["kind"] == "image" else "🗂️")
        emoji = (rec.get("analysis") or {}).get("emoji", "")
        console.print(f"   {i + 1:>2}/{n} {flag} {sc}  {rec['metrics']['perf_multiplier'] or '-'}x  {emoji}")
        prog.bump(h)
        _rebuild(limit)  # keeps the dashboard current while the scan runs

    # Downloads stay one at a time (gentle on Instagram); studying runs in parallel.
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = []
        for i, (post, rec) in enumerate(zip(posts, records)):
            sc = rec["shortcode"]
            rec.setdefault("errors", {})
            if not rec["media"].get("thumb"):
                prog.stage("downloading", h, sc, f"post {i + 1}/{n}")
                try:
                    F.download_media(L, post, rec)
                    rec["errors"].pop("media", None)
                except Exception as e:
                    rec["errors"]["media"] = str(e)
            try:
                fetch.extract_frames(rec)
            except Exception as e:
                rec["errors"]["frames"] = str(e)
            _save(rec)
            prog.event("post_fetched", h, sc, i=i + 1, n=n, post_kind=rec["kind"],
                       thumb=rec["media"].get("thumb"), video=rec["media"].get("video"),
                       likes=rec["likes"], perf=rec["metrics"]["perf_multiplier"])
            futures.append(pool.submit(study, i, rec))
        for f in futures:
            f.result()

    if analyze.enabled() and any(r.get("analysis") for r in records):
        prog.stage("writing playbook", h)
        try:
            summary = analyze.summarize_account(acc, info, records, ctx)
            write_json_atomic(paths.SUMMARIES / f"{h}.json", summary)
            prog.event("account_summary", h, steal_this=summary.get("steal_this") or summary.get("what_gsc_posts_now"),
                       emoji=summary.get("vibe_emoji"))
        except Exception as e:
            prog.event("step_failed", h, step="summary", error=str(e))
    complete = len(records) >= limit or len(records) == info.get("posts_count")
    prog.account(h, state="done" if complete else "partial",
                 error=None if complete else f"only {len(records)} posts available")
    prog.event("account_done", h, n=len(records))


def make_ideas(prog=None, limit=None, n_ideas=18):
    rep = report.build(limit, analyze.MODEL)
    summaries = {a["handle"]: a["summary"] for a in rep["accounts"] if a["group"] != "home"}
    gsc = next((a["summary"] for a in rep["accounts"] if a["group"] == "home"), None)
    if prog:
        prog.stage("dreaming up ideas", detail=f"{n_ideas} ideas from {rep['stats']['analyzed']} posts")
    console.print(f"\n[magenta]Writing {n_ideas} post ideas for GSC...")
    try:
        ideas = analyze.generate_ideas(rep["posts"], summaries, gsc, brand_context(), n=n_ideas)
        write_json_atomic(paths.IDEAS, ideas)
        if prog:
            prog.event("ideas_ready", n=len(ideas["ideas"]))
    except analyze.AnalyzeError as e:
        console.print(f"[red]Idea generation failed: {e}")
        if prog:
            prog.event("step_failed", step="ideas", error=str(e))


def more_ideas(brief, n=5, limit=None):
    """Called from the dashboard's Idea Lab: fresh ideas for a specific brief."""
    rep = report.build(limit, analyze.MODEL)
    summaries = {a["handle"]: a["summary"] for a in rep["accounts"] if a["group"] != "home"}
    gsc = next((a["summary"] for a in rep["accounts"] if a["group"] == "home"), None)
    ideas = analyze.generate_ideas(rep["posts"], summaries, gsc, brand_context(), n=n, brief=brief)
    batches = read_json(paths.EXTRA_IDEAS, []) or []
    batches.append({"brief": brief, **ideas})
    write_json_atomic(paths.EXTRA_IDEAS, batches)
    report.build(limit, analyze.MODEL)
    return ideas
