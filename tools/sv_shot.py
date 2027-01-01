"""Prüf-Fotos Steckbrief in 4 Bereichen (nur Prüfung, Arbeits-Branch). Vorher: app_smoke --fetch und valuecheck --tickers …
    python tools/sv_shot.py vc_sample.json
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import json
import sys
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
from app_smoke import GATE, LIVE, SECS  # noqa: E402
from backend import splitdetail, valuecheck  # noqa: E402

SITE, OUT = ROOT / "site", ROOT / "shots"
TS = ["VRT", "MU", "O", "COST", "MSFT"]


def merge(sample: Path) -> None:
    """Probe-Ergebnis (neues Format) in die veröffentlichte vc.json und die Detaildateien einsetzen."""
    d = SITE / "data"
    try:
        vc = json.loads(urllib.request.urlopen(LIVE + "vc.json", timeout=60).read())
    except Exception as exc:
        print("vc.json:", exc); vc = {"by": {}, "med": {}}
    s, det = valuecheck.slim({"generated": "2026-12-31", "by": json.loads(sample.read_text())})
    vc["by"].update(s["by"])
    (d / "vc.json").write_text(json.dumps(vc, separators=(",", ":")))
    for t, x in det.items():
        f = d / "co" / f"{splitdetail.bucket(t):03d}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            j = json.loads(f.read_text()) if f.exists() else json.loads(urllib.request.urlopen(LIVE + f"co/{f.name}", timeout=60).read())
        except Exception:
            j = {"by": {}}
        j.setdefault("by", {}).setdefault(t, {})["vc"] = x
        f.write_text(json.dumps(j, separators=(",", ":")))


async def shots(url: str) -> list[str]:
    from playwright.async_api import async_playwright
    errs: list[str] = []
    OUT.mkdir(exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for name, vp, light in (("ipad", {"width": 1180, "height": 820}, False), ("iphone", {"width": 390, "height": 844}, False), ("ipad-hell", {"width": 1180, "height": 820}, True)):
            ctx = await b.new_context(viewport=vp, device_scale_factor=2 if name != "ipad-hell" else 1)
            await ctx.add_init_script(f"try{{localStorage.setItem('kairo-gate','{GATE}')}}catch(e){{}}")
            await ctx.add_init_script("try{const k='reversal-finder-v1';const p=JSON.parse(localStorage.getItem(k)||'{}');p.tourDone=1;p.newsSeen='9999';localStorage.setItem(k,JSON.stringify(p))}catch(e){}")
            pg = await ctx.new_page()
            pg.on("pageerror", lambda e, n=name: errs.append(f"{n}: JS-Fehler {e}"))
            clean = 'document.querySelectorAll(".bmodal, #newsBox, .splash, .nw-pop, .ver-pop").forEach(x => x.remove())'
            await pg.goto(f"{url}?nosplash=1&sec=scanner")
            await pg.wait_for_timeout(3000)
            if light:
                await pg.evaluate("state.design = 'light'; save()"); await pg.reload(); await pg.wait_for_timeout(3000)
                await pg.evaluate("goSec('scanner')"); await pg.wait_for_timeout(1500)
            for t in (TS if name == "ipad" else TS[:2]):
                await pg.evaluate(f"sheetOpen('{t}')")
                await pg.wait_for_timeout(3500)
                await pg.evaluate(clean)
                for sec in ("f", "q", "b", "u"):
                    if not await pg.query_selector(f"#ss-{sec}"):
                        errs.append(f"{name} {t}: Bereich {sec} fehlt")
                print(name, t, await pg.evaluate("(document.querySelector('.sv-badge')||{}).textContent"), flush=True)
                await pg.screenshot(path=str(OUT / f"{name}_{t}.png"), full_page=True)
            await pg.evaluate("document.querySelector('[data-ssscr]') && document.querySelector('[data-ssscr]').click()")
            await pg.wait_for_timeout(2500)
            await pg.evaluate(clean)
            await pg.screenshot(path=str(OUT / f"{name}_screener.png"))
            if name == "ipad":              # Reste der Momentum-Strategie in allen Reitern suchen (sichtbarer Text)
                import re
                pat = re.compile(r"Top[ -]?10|Top 20|Momentum|Tausch|Strategie-Depot|Strategie-Test|Kairo-Treffer|Platz 1[–-]20|Puffer|Rangliste|Kaufen beim|Einstieg|Beobachten|70/30|Strategie", re.I)
                for sec in SECS + ["markets", "watch"]:
                    try:
                        await pg.evaluate(f"state.ssT=''; goSec('{sec}')"); await pg.wait_for_timeout(1800); await pg.evaluate(clean)
                        txt = await pg.evaluate("[...document.querySelectorAll('#main, .subnav, nav, .tabs')].map(x => x.innerText).join('\\n')")
                    except Exception as exc:
                        print("REST", sec, "Fehler", exc); continue
                    hits = sorted({ln.strip()[:160] for ln in txt.split("\n") if pat.search(ln)})
                    for h in hits:
                        print("REST", sec, "|", h, flush=True)
            await ctx.close()
        await b.close()
    return errs


def main() -> int:
    merge(Path(sys.argv[1] if len(sys.argv) > 1 else "vc_sample.json"))
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE))
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8767), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    errs = asyncio.run(shots("http://127.0.0.1:8767/index.html"))
    srv.shutdown()
    for e in errs:
        print("FEHLER", e)
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
