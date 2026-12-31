"""Vorschau „Bewertung & Qualität“ (nur Prüfung, kein Teil der App): legt die Stichprobe vc_sample.json als site/data/vc.json
ab (Verläufe in die Detaildateien), öffnet die App und macht Bildschirmfotos der neuen Karte und der Screener-Ansicht.

    python tools/app_smoke.py --fetch && python -m backend.valuecheck --tickers … && python tools/vc_shot.py
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.splitdetail import bucket  # noqa: E402
from backend.valuecheck import combine, slim  # noqa: E402
sys.path.insert(0, str(ROOT / 'tools'))
from app_smoke import GATE  # noqa: E402

SITE, OUT = ROOT / "site", ROOT / "shots"


def prepare() -> None:
    Path("parts").mkdir(exist_ok=True)
    Path("parts/vc_part_0.json").write_text(Path("vc_sample.json").read_text())
    vs, vd = slim(combine([Path("parts/vc_part_0.json")], None))
    (SITE / "data" / "vc.json").write_text(json.dumps(vs, separators=(",", ":")))
    co = SITE / "data" / "co"
    for t, x in vd.items():
        p = co / f"{bucket(t):03d}.json"
        d = json.loads(p.read_text()) if p.exists() else {"by": {}}
        d.setdefault("by", {}).setdefault(t, {})["vc"] = x
        p.write_text(json.dumps(d, separators=(",", ":")))
    print("vc.json:", len(vs["by"]), "Aktien")


async def shots(url: str) -> list[str]:
    from playwright.async_api import async_playwright
    errs: list[str] = []
    OUT.mkdir(exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for name, vp, light in (("ipad", {"width": 1180, "height": 820}, False), ("iphone", {"width": 390, "height": 844}, False), ("ipad-hell", {"width": 1180, "height": 820}, True)):
            ctx = await b.new_context(viewport=vp, device_scale_factor=2)
            await ctx.add_init_script(f"try{{localStorage.setItem('kairo-gate','{GATE}')}}catch(e){{}}")   # wie im App-Test
            await ctx.add_init_script("try{const k='reversal-finder-v1';const p=JSON.parse(localStorage.getItem(k)||'{}');p.tourDone=1;localStorage.setItem(k,JSON.stringify(p))}catch(e){}")
            pg = await ctx.new_page()
            pg.on("pageerror", lambda e: errs.append(f"{name}: {e}"))
            await pg.goto(f"{url}?nosplash=1&sec=scanner")
            await pg.wait_for_timeout(2500)
            await pg.evaluate('document.querySelectorAll(".bmodal, #newsBox, .splash").forEach(x => x.remove())')
            if light:
                await pg.evaluate("state.design = 'light'; save()"); await pg.reload(); await pg.wait_for_timeout(2500)
                await pg.evaluate('document.querySelectorAll(".bmodal, #newsBox, .splash").forEach(x => x.remove())')
            await pg.evaluate("getJson('vc.json')"); await pg.wait_for_timeout(2000)
            have = sorted(p.stem for p in (SITE / "data" / "charts").glob("*.json"))      # im Test gibt es Charts nur für wenige Aktien
            pick = await pg.evaluate(f"{json.dumps(have)}.filter(t => vcOf(t)).slice(0, 4)")
            print(name, "fotografiere", pick, flush=True)
            for t in pick:
                await pg.evaluate(f"state.coTab = 'v'; save(); ctOpen({t!r}, {t!r})")
                await pg.wait_for_timeout(6000)
                print(name, t, "Unternehmens-Kästen:", await pg.evaluate("[...document.querySelectorAll('[id=ctCo]')].map(x => x.dataset.t + (x.offsetParent ? '' : ' (versteckt)'))"), flush=True)
                el = await pg.query_selector(f'[id=ctCo][data-t="{t}"]')
                if not el or not await el.query_selector(".vc"):
                    errs.append(f"{name} {t}: Karte „Bewertung“ fehlt")
                    continue
                await el.scroll_into_view_if_needed()
                await el.screenshot(path=str(OUT / f"{name}_{t}.png"))
            await pg.evaluate("state.scrOn = true; state.scf = {}; goSec('scanner'); scrPreset('qv')")
            await pg.wait_for_timeout(2500)
            await pg.screenshot(path=str(OUT / f"{name}_screener.png"), full_page=False)
            n = await pg.evaluate("scrRows(state.scf).length")
            print(name, "Screener-Vorlage:", n, "Treffer", flush=True)
            await ctx.close()
        await b.close()
    return errs


def main() -> int:
    prepare()
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8765), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    errs = asyncio.run(shots("http://127.0.0.1:8765/index.html"))
    srv.shutdown()
    for e in errs:
        print("FEHLER", e)
    print("Fotos:", sorted(x.name for x in OUT.glob("*.png")))
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
