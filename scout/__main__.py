"""GSC Content Scout command line.

  python -m scout run                 # study every account + open the live dashboard
  python -m scout run --only magicmind neutonic
  python -m scout ideas --n 20        # (re)write the idea board from what's been studied
  python -m scout serve               # just open the dashboard
  python -m scout status              # coverage table: did we get every account?
"""
import argparse
import os
import sys
import time

from dotenv import load_dotenv


def main(argv=None):
    load_dotenv()
    from . import accounts, paths, pipeline, report, server

    p = argparse.ArgumentParser(prog="python -m scout", description="GSC Content Scout")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="fetch, transcribe and analyse every account, then write ideas")
    r.add_argument("--only", nargs="+", metavar="HANDLE", help="only these handles")
    r.add_argument("--limit", type=int, default=15, help="posts per account (default 15)")
    r.add_argument("--ideas", type=int, default=18, help="how many ideas to write (default 18)")
    r.add_argument("--skip-ideas", action="store_true")
    r.add_argument("--redo-analysis", action="store_true", help="re-run Claude on posts already analysed")
    r.add_argument("--no-dashboard", action="store_true", help="don't start the live dashboard")
    r.add_argument("--port", type=int, default=8765)

    i = sub.add_parser("ideas", help="write the idea board from the posts already studied")
    i.add_argument("--n", type=int, default=18)
    i.add_argument("--brief", help="optional theme, e.g. 'exam season in India'")

    s = sub.add_parser("serve", help="open the dashboard")
    s.add_argument("--port", type=int, default=int(os.environ.get("PORT") or 8765))
    s.add_argument("--host", default=os.environ.get("SCOUT_HOST", "127.0.0.1"),
                   help="0.0.0.0 to serve on a cloud host")
    s.add_argument("--no-browser", action="store_true")

    sub.add_parser("status", help="show coverage per account")
    c = sub.add_parser("check-apify", help="fetch one account through Apify and show how Scout reads it")
    c.add_argument("handle", nargs="?", default="magicmind")
    sub.add_parser("report", help="rebuild data/report.json from cached data")

    args = p.parse_args(argv)
    paths.ensure_dirs()

    if args.cmd == "run":
        if args.only:
            unknown = [h for h in args.only if not accounts.by_handle(h)]
            if unknown:
                sys.exit(f"Unknown handle(s): {', '.join(unknown)}. Add them to scout/accounts.py first.")
        if not args.no_dashboard:
            server.serve(args.port, open_browser=True, background=True)
        pipeline.run(handles=args.only, limit=args.limit, redo_analysis=args.redo_analysis,
                     skip_ideas=args.skip_ideas, n_ideas=args.ideas)
        if not args.no_dashboard:
            print("Scan finished - the dashboard stays open. Ctrl+C to quit.")
            try:
                while True:
                    time.sleep(3600)
            except KeyboardInterrupt:
                pass
    elif args.cmd == "ideas":
        if args.brief:
            out = pipeline.more_ideas(args.brief, n=args.n)
            print(f"Added {len(out['ideas'])} ideas for brief: {args.brief}")
        else:
            pipeline.make_ideas(None, n_ideas=args.n)
            report.build()
    elif args.cmd == "serve":
        report.build()
        server.serve(args.port, open_browser=not args.no_browser, host=args.host)
    elif args.cmd == "check-apify":
        import json
        from . import fetch_apify
        out = fetch_apify.check(args.handle)
        print(json.dumps(out, indent=1, ensure_ascii=False, default=str)[:6000])
        ok = out["posts"] and all(p["shortcode"] and p["date"] for p in out["posts"])
        print("\nLooks good ✅" if ok else "\nSomething's off ⚠️  - send this output to whoever maintains Scout")
    elif args.cmd == "report":
        rep = report.build()
        print(f"report.json rebuilt: {rep['stats']}")
    elif args.cmd == "status":
        rep = report.build()
        from rich.console import Console
        from rich.table import Table
        t = Table(title="Coverage - did Scout get through every account?")
        for col in ("Account", "Group", "State", "Posts", "Videos", "Transcribed", "Analysed", "Note"):
            t.add_column(col)
        for a in rep["accounts"]:
            c = a["coverage"]
            ok = c["analyzed"] >= c["target"]
            t.add_row(f"@{a['handle']}", a["group_label"], c["state"], f"{c['fetched']}/{c['target']}",
                      str(c["videos"]), str(c["transcribed"]),
                      f"[{'green' if ok else 'yellow'}]{c['analyzed']}[/]", c["error"] or "")
        Console().print(t)


if __name__ == "__main__":
    main()
