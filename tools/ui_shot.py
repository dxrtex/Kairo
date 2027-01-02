"""Prüf-Fotos Screener, Watchlist und Steckbrief-Chart (nur Prüfung, Arbeits-Branch). Vorher: app_smoke --fetch
    python tools/ui_shot.py
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from app_smoke import GATE, LIVE  # noqa: E402

SITE, OUT = ROOT / "site", ROOT / "shots"
FAVS = ["NVDA", "MSFT", "AAPL", "META", "AMD", "MU", "SNDK", "DELL", "PANW", "CRWD", "RIVN", "UL", "SAP.DE", "ASML", "KO", "JPM", "TSM", "DXCM"]
CLEAN = 'document.querySelectorAll(".bmodal, #newsBox, .splash, .nw-pop, .ver-pop").forEach(x => x.remove())'


async def shots(url: str) -> list[str]:
    from playwright.async_api import async_playwright
    errs: list[str] = []
    OUT.mkdir(exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for name, vp in (("ipad", {"width": 1180, "height": 820}), ("iphone", {"width": 390, "height": 844})):
            ctx = await b.new_context(viewport=vp, device_scale_factor=2)
            await ctx.add_init_script(f"try{{localStorage.setItem('kairo-gate','{GATE}')}}catch(e){{}}")
            await ctx.add_init_script("try{const k='reversal-finder-v1';const p=JSON.parse(localStorage.getItem(k)||'{}');p.tourDone=1;p.newsSeen='9999';localStorage.setItem(k,JSON.stringify(p))}catch(e){}")
            await ctx.add_init_script("try{localStorage.setItem('kairo-merkliste-v1', JSON.stringify(%s))}catch(e){}" % str(FAVS).replace("'", '"'))
            pg = await ctx.new_page()
            pg.on("pageerror", lambda e, n=name: errs.append(f"{n}: JS-Fehler {e}"))
            await pg.goto(f"{url}?nosplash=1&sec=scanner")
            await pg.wait_for_timeout(4000)
            await pg.evaluate(CLEAN)
            # Screener-Tabelle
            await pg.evaluate("state.scrOn = true; state.ssT = ''; save(); render()")
            await pg.wait_for_timeout(2500); await pg.evaluate(CLEAN)
            print(name, "Screener-Kopf:", await pg.evaluate("[...document.querySelectorAll('.scr-t th')].map(x=>x.textContent).join(' | ')"), flush=True)
            await pg.screenshot(path=str(OUT / f"{name}_1_screener.png"))
            await pg.evaluate("document.querySelector('[data-scq=\"scb\"][data-v=\"hi\"]').click()")
            await pg.wait_for_timeout(1500); await pg.evaluate(CLEAN)
            print(name, "Screener Score ab 75:", await pg.evaluate("(document.querySelector('.scr .sc-n')||{}).textContent"), flush=True)
            await pg.screenshot(path=str(OUT / f"{name}_2_screener_score75.png"))
            await pg.evaluate("document.querySelector('[data-scq=\"scb\"][data-v=\"hi\"]').click()")
            # Watchlist
            await pg.evaluate("state.scrOn = false; state.view = 'mine'; save(); render()")
            await pg.wait_for_timeout(3000); await pg.evaluate(CLEAN)
            print(name, "Watchlist-Kopf:", await pg.evaluate("[...document.querySelectorAll('.lf-wlsc th')].map(x=>x.textContent).join(' | ')"), flush=True)
            await pg.screenshot(path=str(OUT / f"{name}_3_watchlist.png"), full_page=True)
            # Steckbrief mit Kerzen-Chart
            for t in ("RIVN", "NVDA"):
                await pg.evaluate(f"sheetOpen('{t}')")
                await pg.wait_for_timeout(4500); await pg.evaluate(CLEAN)
                has = await pg.evaluate("!!document.querySelector('#ssCv canvas')")
                print(name, t, "Kerzen-Chart:", has, "| Score:", await pg.evaluate("(document.querySelector('.sv-badge')||{}).textContent"), flush=True)
                if not has and t == "NVDA":
                    errs.append(f"{name} {t}: kein Kerzen-Chart")
                await pg.screenshot(path=str(OUT / f"{name}_4_{t}.png"))
                if t == "NVDA":
                    await pg.evaluate("document.querySelector('#ss-u') && document.querySelector('#ss-u').scrollIntoView()")
                    await pg.wait_for_timeout(800)
                    print(name, "Urteil:", await pg.evaluate("[...document.querySelectorAll('.sv-fz, .sv-calc, .vc-warn div')].map(x=>x.innerText).join(' || ')"), flush=True)
                    await pg.screenshot(path=str(OUT / f"{name}_6_NVDA_urteil.png"))
            await pg.evaluate("document.querySelector('[data-ssfs]').click()")
            await pg.wait_for_timeout(1500)
            await pg.screenshot(path=str(OUT / f"{name}_5_vollbild.png"))
            await ctx.close()
        await b.close()
    return errs


TOUR = ["today", "scanner", "chart", "calendar", "depot"]


async def tour(url: str) -> list[str]:
    """Rundgang: jeder Reiter auf iPad und iPhone, dunkel und hell, ganze Seite – dazu Steckbriefe einer Auslandsaktie."""
    from playwright.async_api import async_playwright
    errs: list[str] = []
    OUT.mkdir(exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for name, vp in (("ipad", {"width": 1180, "height": 820}), ("iphone", {"width": 390, "height": 844})):
            for theme in ("dark", "light"):
                ctx = await b.new_context(viewport=vp, device_scale_factor=1, color_scheme=theme)
                await ctx.add_init_script(f"try{{localStorage.setItem('kairo-gate','{GATE}')}}catch(e){{}}")
                await ctx.add_init_script("try{const k='reversal-finder-v1';const p=JSON.parse(localStorage.getItem(k)||'{}');p.tourDone=1;p.newsSeen='9999';p.design=('%s'==='light'?'postfach':'postfach-classic');localStorage.setItem(k,JSON.stringify(p))}catch(e){}" % theme)
                await ctx.add_init_script("try{localStorage.setItem('kairo-merkliste-v1', JSON.stringify(%s))}catch(e){}" % str(FAVS).replace("'", '"'))
                pg = await ctx.new_page()
                pg.on("pageerror", lambda e, n=f"{name}/{theme}": errs.append(f"{n}: JS-Fehler {e}"))
                for sec in TOUR:
                    await pg.goto(f"{url}?nosplash=1&sec={sec}")
                    await pg.wait_for_timeout(3500)
                    await pg.evaluate(CLEAN)
                    await pg.screenshot(path=str(OUT / f"t_{name}_{theme}_{sec}.png"), full_page=True)
                if theme == "dark":
                    for t in ("NESN.SW", "0700.HK", "ABBV", "GM", "JPM", "005930.KS"):
                        await pg.goto(f"{url}?nosplash=1&sec=scanner")
                        await pg.wait_for_timeout(3000)
                        await pg.evaluate(f"sheetOpen('{t}')")
                        await pg.wait_for_timeout(4000); await pg.evaluate(CLEAN)
                        print(name, t, "Score:", await pg.evaluate("(document.querySelector('.sv-badge')||{}).textContent"),
                              "| Quelle:", await pg.evaluate("(document.querySelector('.vc-src')||{}).textContent"),
                              "| Fazit:", await pg.evaluate("[...document.querySelectorAll('.sv-fz, .vc-warn div, .ss-k')].map(x=>x.innerText.replace(/\\s+/g,' ')).join(' || ')"), flush=True)
                        await pg.screenshot(path=str(OUT / f"t_{name}_sheet_{t}.png"), full_page=True)
                await ctx.close()
        await b.close()
    return errs


def extra() -> None:
    import urllib.request
    sys.path.insert(0, str(ROOT))
    from backend import splitdetail
    for rel in ("vc.json",):
        try:
            (SITE / "data" / rel).write_bytes(urllib.request.urlopen(LIVE + rel, timeout=60).read())
        except Exception as exc:
            print("Laden", rel, exc)
    for t in ("RIVN", "NVDA", "MSFT", "NESN.SW", "0700.HK", "ABBV", "GM", "JPM", "005930.KS"):
        for rel in (f"charts/{t}.json", f"co/{splitdetail.bucket(t):03d}.json"):
            f = SITE / "data" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            try:
                f.write_bytes(urllib.request.urlopen(LIVE + rel, timeout=60).read())
            except Exception as exc:
                print("Laden", rel, exc)


def main() -> int:
    extra()
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE))
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8768), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    errs = asyncio.run((tour if "--tour" in sys.argv else shots)("http://127.0.0.1:8768/index.html"))
    srv.shutdown()
    for e in errs:
        print("FEHLER", e)
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
