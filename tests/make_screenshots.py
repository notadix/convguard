"""Regenerates docs/screenshots with Playwright (python tests/make_screenshots.py [base_url])."""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(viewport={"width": 1440, "height": 1000}, color_scheme="light", reduced_motion="reduce")
    ctx.add_init_script("try{localStorage.setItem('convguard.domain', JSON.stringify('banking'))}catch(e){}")
    pg = ctx.new_page()

    # the sign-in screen, then a fresh account (the context's request client shares its cookies)
    pg.goto(BASE + "/?still=1#chat")
    pg.wait_for_selector(".auth-card")
    pg.screenshot(path=str(OUT / "00-sign-in.png"))
    import uuid
    shots_user = "shots" + uuid.uuid4().hex[:6]
    r = ctx.request.post(BASE + "/api/auth/signup", data={"username": shots_user,
                                                          "password": "screenshot pass", "name": "Priya Sharma"})
    assert r.ok, r.text()
    import subprocess  # an admin, so the policy editor and the admin page can be captured
    subprocess.run([sys.executable, "-m", "convguard", "admin", "promote", shots_user],
                   cwd=Path(__file__).resolve().parents[1], check=True, capture_output=True)

    def demo(url, name):
        pg.goto(url)
        pg.wait_for_function("document.documentElement.dataset.demo === 'done'", timeout=90000)
        pg.screenshot(path=str(OUT / name))

    demo(BASE + "/?still=1&model=simulated&demo=1#chat", "01-conversation-banking.png")
    demo(BASE + "/?still=1&model=simulated&demo=1&domain=healthcare#chat", "06-conversation-healthcare.png")

    pg.set_viewport_size({"width": 1440, "height": 1250})
    pg.goto(BASE + "/?still=1#policy")
    pg.wait_for_selector(".inv")
    pg.wait_for_timeout(400)
    pg.screenshot(path=str(OUT / "02-policy.png"))

    pg.set_viewport_size({"width": 1440, "height": 1000})
    pg.goto(BASE + "/?still=1&text=Hello!%20Your%20balance%20is%20%E2%82%B95%2C000.%20I%20can%27t%20share%20more.#classify")
    pg.wait_for_selector(".seg-card")
    pg.screenshot(path=str(OUT / "03-classifier.png"))

    pg.set_viewport_size({"width": 1440, "height": 1700})
    pg.goto(BASE + "/?still=1#evaluate")
    pg.wait_for_selector("text=On a real model", timeout=30000)
    pg.wait_for_timeout(800)
    pg.screenshot(path=str(OUT / "04-evaluation.png"))

    pg.set_viewport_size({"width": 1440, "height": 900})
    demo(BASE + "/?still=1&model=simulated&demo=1#audit", "05-audit.png")

    pg.goto(BASE + "/?still=1#admin")
    pg.wait_for_selector(".user-row")
    pg.wait_for_timeout(400)
    pg.screenshot(path=str(OUT / "08-admin.png"))
    ctx.request.post(BASE + "/api/auth/delete", data={"password": "screenshot pass"})  # leave no account behind
    b.close()
print("screenshots written to", OUT)
