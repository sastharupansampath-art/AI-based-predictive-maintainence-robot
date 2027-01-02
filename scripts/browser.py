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
    page.on(
        "response",
        lambda response: errors.append("HTTP 404") if response.status == 404 else None,
    )
    page.goto(f"http://127.0.0.1:{int(os.getenv('PM_HTTP_PORT', '8080'))}")
    icon = page.locator('link[rel="icon"]').get_attribute("href")
    assert icon and page.request.get(page.url.rstrip("/") + icon).status == 200
    page.wait_for_selector("#values article")
    assert "valid" in page.locator("#provenance").inner_text()
    page.set_viewport_size({"width": 390, "height": 820})
    page.locator("#start").click()
    page.wait_for_selector("#stop:enabled")
    page.locator("#stop").click()
    page.wait_for_selector("#start:enabled")
    page.select_option("#scenario", "overheating")
    with page.expect_response(
        lambda r: r.url.endswith("/api/v1/inspections") and r.request.method == "POST"
    ) as response:
        page.locator("#start").click()
    job = response.value.json()["inspection_id"]
    page.wait_for_selector("#stop:enabled")
    page.wait_for_function(
        """() => document.querySelector('#condition').className==='ALARM' && document.querySelector('#provenance').textContent.includes('Live')"""
    )
    page.wait_for_selector("#start:enabled")
    page.locator('a[href="#reports"]').click()
    page.wait_for_selector(f'a[download="{job}.json"]')
    report = page.evaluate(
        "async id => (await fetch('/api/v1/reports/'+id)).json()", job
    )
    assert (
        report["inspection"]["status"] == "completed" and len(report["readings"]) == 100
    )
    assert report["alerts"][0]["severity"] == "ALARM"
    page.locator('a[href="#alerts"]').click()
    page.locator("#log button").first.click()
    page.wait_for_function(
        """() => document.querySelector('#log .entry').textContent.includes('Acknowledged')"""
    )
    for link in page.locator("nav a").all():
        link.click()
        assert page.locator("section:visible").count()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    print(
        "Browser start, stop, live alarm, report, acknowledgement and six views passed"
    )
    browser.close()
