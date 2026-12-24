import os

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium")
    )
    page = browser.new_page(
        http_credentials=dict(username="operator", password=os.environ["PM_OPERATOR"])
    )
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"http://127.0.0.1:{int(os.getenv('PM_HTTP_PORT', '8080'))}")
    page.wait_for_selector("#values article")
    assert "valid" in page.locator("#provenance").inner_text()
    page.set_viewport_size({"width": 390, "height": 820})
    page.locator("#start").click()
    page.wait_for_selector("#stop:enabled")
    page.locator("#stop").click()
    page.wait_for_selector("#start:enabled")
    for link in page.locator("nav a").all():
        link.click()
        assert page.locator("section:visible").count()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    print("Browser start, stop and six views passed")
    browser.close()
