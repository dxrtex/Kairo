"""Prüf-Fotos „Screener als Hauptwerkzeug“ (nur Prüfung): Screener, Suche, Steckbrief, ETF, Heute, Depot – iPad, iPhone, hell.
    python tools/app_smoke.py --fetch && python tools/ss_shot.py
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import sys
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from app_smoke import GATE, LIVE  # noqa: E402

SITE, OUT = ROOT / "site", ROOT / "shots"


async def shots(url: str) -> list[str]:
    from playwright.async_api import async_playwright
    errs: list[str] = []
    OUT.mkdir(exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for name, vp, light in (("ipad", {"width": 1180, "height": 820}, False), ("iphone", {"width": 390, "height": 844}, False), ("ipad-hell", {"width": 1180, "height": 820}, True)):
            ctx = await b.new_context(viewport=vp, device_scale_factor=2)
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
            await pg.evaluate(clean)
            await pg.screenshot(path=str(OUT / f"{name}_1_screener.png"))
            txt = await pg.inner_text("#main")
            for bad in ("Kaufen", "Beobachten", "Einstieg"):
                if f"\n{bad}" in txt or txt.startswith(bad):
                    errs.append(f"{name}: „{bad}“ steht noch im Screener")
            await pg.fill("#search", "micro")
            await pg.wait_for_timeout(1500)
            await pg.screenshot(path=str(OUT / f"{name}_2_suche.png"))
            if not await pg.query_selector(".ss-res [data-ssopen]"):
                errs.append(f"{name}: Suche zeigt keine Treffer")
            await pg.evaluate("sheetOpen('MSFT')")
            await pg.wait_for_timeout(4000)
            await pg.evaluate(clean)
            if not await pg.query_selector(".ss .ss-ks"):
                errs.append(f"{name}: Steckbrief fehlt")
            await pg.screenshot(path=str(OUT / f"{name}_3_steckbrief.png"), full_page=True)
            for sec in ("etf", "today", "depot"):
                await pg.evaluate(f"goSec('{sec}')")
                await pg.wait_for_timeout(2500)
                await pg.evaluate(clean)
                await pg.screenshot(path=str(OUT / f"{name}_4_{sec}.png"), full_page=sec == "etf")
            nav = await pg.evaluate("[...document.querySelectorAll('.tab')].filter(x => x.offsetParent).map(x => x.textContent.trim())")
            print(name, "Navigation:", nav, flush=True)
            await ctx.close()
        await b.close()
    return errs


def main() -> int:
    try:
        (SITE / "data" / "vc.json").write_bytes(urllib.request.urlopen(LIVE + "vc.json", timeout=60).read())
    except Exception as exc:
        print("vc.json:", exc)
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8766), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    errs = asyncio.run(shots("http://127.0.0.1:8766/index.html"))
    srv.shutdown()
    for e in errs:
        print("FEHLER", e)
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
