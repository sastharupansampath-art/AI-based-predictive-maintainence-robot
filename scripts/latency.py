import os
from datetime import datetime

import numpy as np
from e2e import api
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium")
    )
    page = browser.new_page(
        http_credentials=dict(username="operator", password=os.environ["PM_OPERATOR"])
    )
    page.goto(f"http://127.0.0.1:{int(os.getenv('PM_HTTP_PORT', '8080'))}")
    page.wait_for_selector("#start:enabled")
    page.evaluate("""() => {
 const stamp=document.querySelector('#stamp');
 window.ages=[];let prev=stamp.dataset.utc;
 new MutationObserver(()=>{
 let t=stamp.dataset.utc;
 if(t && t!==prev){prev=t;ages.push(Date.now()-Date.parse(t))}
 }).observe(stamp,{attributes:true})
 }""")
    i = api("inspections", {"scenario": "normal"})["inspection_id"]
    page.wait_for_selector("#stop:enabled")
    page.wait_for_selector("#start:enabled")
    ages = page.evaluate("ages")
    r = api("reports/" + i)["readings"]
    times = [datetime.fromisoformat(x["received_at_utc"]) for x in r]
    hz = (len(times) - 1) / (times[0] - times[-1]).total_seconds()
    print(
        f"Local simulation delivered {len(r)} rows at {hz:.2f} Hz. Event creation to DOM change for {len(ages)} distinct displayed frames was {np.percentile(ages, 95):.0f} ms p95, {max(ages)} ms maximum."
    )
    assert len(r) == 100 and len(ages) > 10 and np.percentile(ages, 95) < 1000
    browser.close()
