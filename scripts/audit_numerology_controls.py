"""Local synthetic-account accessibility smoke test (never use production).
Requires Playwright and an installed Chromium. Run from the repository root:
    python scripts/audit_numerology_controls.py --chromium /path/to/chromium
Computed contrast is a screening estimate, not a WCAG conformance certification.
"""

import argparse
import json
import os
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright
from werkzeug.serving import WSGIRequestHandler, make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Even if this utility runs inside a configured dev environment, use only local content.
os.environ["NUMEROLOGY_EDITORIAL_DATABASE_URL"] = ""
from numerology_suite import create_app

CHECK = r"""() => {
const ctx=document.createElement('canvas').getContext('2d',{willReadFrequently:true});
function rgba(c) {ctx.clearRect(0,0,1,1);ctx.fillStyle='#000';ctx.fillStyle=c;ctx.fillRect(0,0,1,1);const a=ctx.getImageData(0,0,1,1).data;return [a[0],a[1],a[2],a[3]/255];}
function over(f,b) {return [0,1,2].map(i=>f[i]*f[3]+b[i]*(1-f[3])).concat(1);}
function luminance(c) {const a=c.slice(0,3).map(x=>{x/=255;return x<=.04045?x/12.92:((x+.055)/1.055)**2.4});return a[0]*.2126+a[1]*.7152+a[2]*.0722;}
function contrast(a,b){let x=luminance(a),y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)}
function bg(el){
  let list=[];for(let e=el;e;e=e.parentElement){const s=getComputedStyle(e);list.push({color:s.backgroundColor,image:s.backgroundImage})};
  let b=[255,255,255,1],gradient=null;
  for(const l of list.reverse()){
    const c=rgba(l.color);if(c[3]>.99)gradient=null;
    b=over(c,b);
    if(l.image!=='none') {
      // For gradients use the color stops as conservative candidate backgrounds.
      const matches=l.image.match(/rgba?\([^)]*\)|#[0-9a-f]{3,8}\b/g)||[];
      if(matches.length)gradient=matches.map(x=>over(rgba(x),b));
    }
  }
  return [b,gradient];
}
const results=[];
for(const el of document.querySelectorAll('button,input[type=submit],input[type=button],input[type=reset],[role=button],a,summary,label[class*=motion]')){
  const s=getComputedStyle(el),r=el.getBoundingClientRect();
  if(!el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})||r.width<1||r.height<1)continue;
  const label=(el.innerText||el.value||el.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,90);
  if(!label)continue;
  // Multi-line composite cards have distinct foreground colors on child content.
  if(el.tagName==='A' && label.length>70 && el.querySelector('h2,h3,p'))continue;
  const [b,gradient]=bg(el), f=rgba(s.color);
  let alpha=1;for(let e=el;e;e=e.parentElement)alpha*=Number(getComputedStyle(e).opacity);
  f[3]*=alpha;
  let sample=[b];
  if(gradient&&rgba(s.backgroundColor)[3]<.99)sample=gradient;
  const ratios=sample.map(x=>contrast(over(f,x),x));
  const ratio=Math.min(...ratios);
  results.push({label,class:typeof el.className==='string'?el.className:'',tag:el.tagName,fg:s.color,bg:s.backgroundColor,inherited:b.map(v=>Math.round(v)),bgImage:s.backgroundImage,ratio:Math.round(ratio*100)/100,disabled:el.matches(':disabled,[aria-disabled=true]'),width:Math.round(r.width),height:Math.round(r.height),href:el.getAttribute('href')||'',opacity:alpha});
}
return {results,overflow:document.documentElement.scrollWidth>innerWidth,viewport:innerWidth,doc:document.documentElement.scrollWidth};
}"""


class Quiet(WSGIRequestHandler):
    def log(self, *args, **kwargs):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chromium", help="Optional path to an installed Chromium binary"
    )
    parser.add_argument("--report", type=Path, default=Path("ui-control-audit.json"))
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail on enabled visible controls below 4.5:1",
    )
    args = parser.parse_args()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as td:
        db = Path(td) / "ui.sqlite"
        wsgi = create_app(
            {
                "TESTING": True,
                "DATABASE": str(db),
                "SECRET_KEY": "audit-test-" + "x" * 40,
                "PILOT_CODE": "test-only-invite-2026",
                "SESSION_COOKIE_SECURE": False,
                "NUMEROLOGY_ADMIN_OWNER_ID": "1",
                "EMAIL_DELIVERY_ENABLED": False,
                "TELEGRAM_BRIDGE_TOKEN": "fixture-" + ("a" * 40),
                "TELEGRAM_PEPPER": "fixture-" + ("b" * 40),
                "TELEGRAM_BOT_USERNAME": "FixtureAuditBot",
                "OWNER_RECOVERY_DIGEST": "0" * 64,
                "OWNER_RECOVERY_DEADLINE": str(int(time.time()) + 3600),
                "NUMEROLOGY_WFP_ACCOUNT": "fixture_merchant",
                "NUMEROLOGY_WFP_SECRET": "fixture-not-real-merchant-secret",
                "NUMEROLOGY_WFP_DOMAIN": "example.test",
                "NUMEROLOGY_WFP_MODE": "live",
                "NUMEROLOGY_WFP_LIVE_ENABLED": True,
                "NUMEROLOGY_WFP_TERMS": "https://example.test/terms",
                "NUMEROLOGY_WFP_SUPPORT": "https://example.test/support",
            }
        )
        app = wsgi.app
        server = make_server("127.0.0.1", 0, wsgi, request_handler=Quiet)
        Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        route_list = []
        excluded = (
            "/static",
            "/api/",
            "/payments/",
            "/telegram/login",
            "/robots",
            "/sitemap",
        )
        for r in app.url_map.iter_rules():
            if (
                "GET" in r.methods
                and "<" not in r.rule
                and not r.rule.startswith(excluded)
            ):
                route_list.append(r.rule)
        route_list += [
            "/numerology/",
            "/learn/search?q=8",
            "/learn/situations?q=работа",
        ]
        route_list += [f"/learn/numbers/{i}" for i in range(1, 10)]
        route_list += [f"/atlas/numbers/{i}" for i in range(1, 10)]
        from situation_cases import CASES

        route_list += [
            f"/learn/situations/{next(x for x in CASES if x.topic == topic).id}"
            for topic in dict.fromkeys(x.topic for x in CASES)
        ]
        from public_articles import STARTER_ARTICLES

        for slug, *_ in STARTER_ARTICLES:
            route_list += [
                "/articles/" + slug,
                "/admin/editorial/edit/" + slug,
                "/admin/editorial/preview/" + slug,
            ]
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=args.chromium,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            ctx = browser.new_context(
                viewport={"width": 390, "height": 844},
                is_mobile=True,
                has_touch=True,
                locale="ru-RU",
            )
            ctx.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith(base + "/")
                    else route.abort()
                ),
            )
            page = ctx.new_page()
            page.set_default_timeout(10000)
            # Registration page guest audit, then a synthetic owner account on a temporary database only.
            page.goto(base + "/register")
            page.locator("[name=login]").fill("audit-owner")
            page.locator("[name=password]").fill("test-only-password-123")
            page.locator("[name=invite]").fill("test-only-invite-2026")
            page.locator("form.fields button").click()
            with sqlite3.connect(db) as connection:
                connection.execute(
                    "INSERT INTO numerology_reading(user_id,birth,saved) VALUES(1,'2000-02-17','2026-12-27')"
                )
                reading = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
            route_list += [f"/cabinet/reading?id={reading}"]
            # Create a local fictional game via the existing UI request.
            page.goto(base + "/lila")
            token = page.locator("[name=csrf]").first.get_attribute("value")
            started = ctx.request.post(
                base + "/lila/start",
                form={
                    "csrf": token,
                    "intention": "Проверка интерфейса",
                    "confirm": "1",
                },
                max_redirects=0,
            )
            if started.status == 303:
                route_list.append(urlsplit(started.headers["location"]).path)
            route_list += [
                "/admin#" + key
                for key in (
                    "accounts",
                    "roles",
                    "security",
                    "features",
                    "email",
                    "audit",
                )
            ]
            # Existing-record state: submit only to the temporary local journal.
            page.goto(base + "/cabinet/self-discovery")
            journal = page.locator("#journal form.sd-form").first
            journal.locator("[name=mood]").select_option("calm")
            journal.locator("[name=topic]").select_option("work")
            journal.locator("[name=event]").fill("Тестовая запись")
            journal.locator("[name=consent]").check()
            journal.locator("button[name=action][value=journal_save]").click()
            assert (
                page.locator("button[name=action][value=journal_save]").inner_text()
                == "Обновить запись"
            )
            routes = list(dict.fromkeys(route_list))
            data = []
            errors = []
            for width, height in [(390, 844), (1440, 960), (320, 720)]:
                page.set_viewport_size({"width": width, "height": height})
                # Audit every HTML route family with representative values.
                for route in routes:
                    try:
                        resp = page.goto(
                            base + route, wait_until="domcontentloaded", timeout=15000
                        )
                        page.evaluate("document.fonts.ready")
                        # Reveal optional form controls but not unrelated hidden UI.
                        page.evaluate(
                            "document.querySelectorAll('details').forEach(e=>{if(e.querySelector('form,button,[role=button]'))e.open=true})"
                        )
                        result = page.evaluate(CHECK)
                        status = (
                            resp.status if resp is not None else 200
                        )  # same-document fragment navigation
                        data.append(
                            {
                                "route": route,
                                "width": width,
                                "status": status,
                                "actual": urlsplit(page.url).path,
                                **result,
                            }
                        )
                        if status != 200:
                            errors.append((route, width, status))
                            print("HTTP", status, route, flush=True)
                    except PlaywrightError as e:
                        errors.append((route, width, str(e)[:200]))
                        print("ERROR", route, str(e)[:200], flush=True)
                # Render the actual result of the two-date form with fictional dates.
                page.goto(base + "/pair")
                page.locator("[name=first_date]").fill("2000-02-17")
                page.locator("[name=second_date]").fill("2001-04-14")
                page.locator("input[name=consent]").check()
                page.locator("[name=action][value=preview]").click()
                assert page.locator("[name=action][value=pdf]").count() == 1
                data.append(
                    {
                        "route": "/pair (result)",
                        "width": width,
                        "status": 200,
                        "actual": "/pair",
                        **page.evaluate(CHECK),
                    }
                )
                # Focus/hover on the formerly invisible journal control.
                page.goto(base + "/cabinet/self-discovery")
                save = page.locator("button[name=action][value=journal_save]")
                save.focus()
                data.append(
                    {
                        "route": "/cabinet/self-discovery (focus)",
                        "width": width,
                        "status": 200,
                        "actual": "/cabinet/self-discovery",
                        **page.evaluate(CHECK),
                    }
                )
                save.hover()
                data.append(
                    {
                        "route": "/cabinet/self-discovery (hover)",
                        "width": width,
                        "status": 200,
                        "actual": "/cabinet/self-discovery",
                        **page.evaluate(CHECK),
                    }
                )
                print("viewport done", width, len(routes), flush=True)
            # Additional signed-out views, which differ from signed-in header.
            guest = browser.new_page(
                viewport={"width": 390, "height": 844}, locale="ru-RU", is_mobile=True
            )
            guest.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith(base + "/")
                    else route.abort()
                ),
            )
            for route in [
                "/",
                "/login",
                "/register",
                "/password-recovery",
                "/owner-recovery",
                "/pair",
                "/numerology/",
            ]:
                resp = guest.goto(base + route, wait_until="domcontentloaded")
                guest.evaluate("document.fonts.ready")
                data.append(
                    {
                        "route": route + " (guest)",
                        "width": 390,
                        "status": resp.status,
                        "actual": urlsplit(guest.url).path,
                        **guest.evaluate(CHECK),
                    }
                )
            # A regular synthetic customer: paid-order preview without any payment submission.
            page.goto(base + "/admin/commerce")
            token = page.locator("[name=csrf]").first.get_attribute("value")
            configured = ctx.request.post(
                base + "/admin/commerce",
                form={
                    "csrf": token,
                    "revision": "0",
                    "mode": "paid",
                    "price": "199.00",
                    "confirm": "1",
                },
                max_redirects=0,
            )
            assert configured.status == 303
            guest.goto(base + "/register")
            guest.locator("[name=login]").fill("audit-customer")
            guest.locator("[name=password]").fill("test-only-password-123")
            guest.locator("[name=invite]").fill("test-only-invite-2026")
            guest.locator("form.fields button").click()
            guest.goto(base + "/cabinet/reading")
            token = guest.locator("[name=csrf]").first.get_attribute("value")
            order = guest.request.post(
                base + "/cabinet/reading",
                form={
                    "csrf": token,
                    "action": "buy",
                    "birth": "2000-02-17",
                    "revision": "1",
                    "purchase_consent": "1",
                },
                max_redirects=0,
            )
            assert order.status == 303
            order_path = urlsplit(order.headers["location"]).path
            for width, height in [(390, 844), (1440, 960)]:
                guest.set_viewport_size({"width": width, "height": height})
                for route in [
                    order_path,
                    "/cabinet/orders",
                    "/cabinet",
                    "/cabinet/security",
                ]:
                    resp = guest.goto(base + route)
                    data.append(
                        {
                            "route": route + " (customer)",
                            "width": width,
                            "status": resp.status,
                            "actual": urlsplit(guest.url).path,
                            **guest.evaluate(CHECK),
                        }
                    )
            browser.close()
            args.report.write_text(json.dumps(data, ensure_ascii=False, indent=2))
            bad = defaultdict(
                lambda: {"ratio": 21, "routes": set(), "labels": set(), "sample": None}
            )
            for row in data:
                for c in row.get("results", []):
                    if c["ratio"] >= 4.5 or c["disabled"]:
                        continue
                    key = (
                        c["tag"],
                        c["class"],
                        c["fg"],
                        c["bg"],
                        tuple(c["inherited"]),
                    )
                    item = bad[key]
                    item["ratio"] = min(item["ratio"], c["ratio"])
                    item["routes"].add(row["route"])
                    item["labels"].add(c["label"])
                    item["sample"] = c
            for k, v in sorted(bad.items(), key=lambda item: item[1]["ratio"]):
                print(
                    f"{v['ratio']:4.2f} {k} {sorted(v['labels'])[:4]} {sorted(v['routes'])[:5]}"
                )
            print(
                "TOTAL",
                len(data),
                "views",
                sum(len(r["results"]) for r in data),
                "controls",
                "unmatched contrast groups",
                len(bad),
            )
            print(
                "OVERFLOW",
                [(r["route"], r["width"], r["doc"]) for r in data if r["overflow"]],
            )
        server.shutdown()
        if args.strict and (bad or errors or any(r["status"] != 200 for r in data)):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
