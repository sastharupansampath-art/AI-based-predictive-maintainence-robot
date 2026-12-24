const el = (id) => document.getElementById(id);
const fields = {
  vibration_rms: ["Vibration RMS", "m/s²"],
  vibration_peak: ["Peak", "m/s²"],
  temperature: ["Temperature", "°C"],
  motor_current: ["Current", "A"],
  motor_voltage: ["Voltage", "V"],
  obstacle_distance: ["Clearance", "m"],
};
const date = (t) => new Date(t).toLocaleString();
function node(tag, text, cls = "") {
  let n = document.createElement(tag);
  n.textContent = text;
  n.className = cls;
  return n;
}
async function api(path, body) {
  const response = await fetch(
    "/api/" + path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-PM": "1" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "Request failed");
  return data;
}
function route() {
  const page = location.hash.slice(1) || "overview";
  document.querySelectorAll("nav a").forEach((a) => {
    a.classList.toggle("selected", a.hash === "#" + page);
    if (a.className) el("title").textContent = a.textContent;
  });
  document
    .querySelectorAll("section")
    .forEach((n) => (n.hidden = !n.dataset.view.split(" ").includes(page)));
}
onhashchange = route;
route();
async function action(path, body = {}) {
  try {
    await api(path, body);
    el("feedback").textContent = "";
    await refresh();
  } catch (e) {
    el("feedback").textContent = e.message;
  }
}
el("start").onclick = () =>
  action("inspections", { scenario: el("scenario").value });
el("stop").onclick = () => action("stop");
function latest(d) {
  const a = d.assessment;
  el("condition").textContent = a.state + " · Last assessment";
  el("condition").className = a.state;
  el("stamp").textContent = d.source_mode + " · " + date(d.event_time_utc);
  el("stamp").dataset.utc = d.event_time_utc;
  el("reason").textContent =
    a.reasons.join(" · ") || "Within synthetic baseline";
  el("values").replaceChildren(
    ...Object.entries(fields).map(([key, [name, unit]]) => {
      const box = node("article", name),
        m = d.measurements[key];
      box.append(
        node(
          "strong",
          m?.quality === "good" && m.value !== null ? m.value.toFixed(2) : "—",
        ),
        node("span", unit + " · " + (m?.quality || "missing")),
      );
      return box;
    }),
  );
}
function plot(rows) {
  el("plots").replaceChildren(
    ...Object.entries(fields).map(([key, [name, unit]]) => {
      const values = rows.map((r) =>
        r.measurements[key]?.quality === "good"
          ? r.measurements[key].value
          : null,
      );
      const good = values.filter(Number.isFinite),
        box = node("article", name + " · " + unit);
      if (!good.length) {
        box.append(node("p", "No valid samples"));
        return box;
      }
      const lo = Math.min(...good),
        hi = Math.max(...good),
        c = node("canvas", "");
      c.width = 680;
      c.height = 220;
      const ctx = c.getContext("2d");
      ctx.strokeStyle = "#08746c";
      ctx.lineWidth = 3;
      ctx.beginPath();
      let gap = true;
      values.forEach((v, i) => {
        if (v === null) {
          gap = true;
          return;
        }
        ctx[gap ? "moveTo" : "lineTo"](
          6 + (668 * i) / Math.max(1, values.length - 1),
          hi === lo ? 110 : 205 - (190 * (v - lo)) / (hi - lo),
        );
        gap = false;
      });
      ctx.stroke();
      box.append(
        c,
        node(
          "span",
          lo.toFixed(2) +
            " – " +
            hi.toFixed(2) +
            " · " +
            good.length +
            " samples",
        ),
      );
      return box;
    }),
  );
}
async function historyPlot() {
  const id = el("range").value;
  plot(
    (await api("history?limit=1000&id=" + encodeURIComponent(id))).reverse(),
  );
}
el("range").onchange = historyPlot;
async function refresh() {
  const [jobs, alerts] = await Promise.all([api("inspections"), api("alerts")]);
  const range = el("range"),
    selected = range.value;
  range.replaceChildren(
    new Option("Recent readings", ""),
    ...jobs.map(
      (j) => new Option(date(j.started) + " · " + j.scenario, j.inspection_id),
    ),
  );
  range.value = selected;
  el("runs").replaceChildren(
    ...jobs.map((j) => {
      const line = node(
        "div",
        date(j.started) +
          " · " +
          j.mode +
          " · " +
          j.scenario +
          " · " +
          j.status,
        "row entry",
      );
      const a = node("a", "Download JSON");
      a.href = "/api/reports/" + j.inspection_id;
      a.download = j.inspection_id + ".json";
      line.append(a);
      return line;
    }),
  );
  el("log").replaceChildren(
    ...alerts.map((a) => {
      const line = node(
        "div",
        date(a.created) + " · " + a.severity + " · " + a.reason,
        "row entry",
      );
      const btn = node("button", "Acknowledge");
      btn.onclick = () => action("alerts/" + a.message_id + "/ack");
      line.append(
        a.acknowledged
          ? node("span", "Acknowledged " + date(a.acknowledged))
          : btn,
      );
      return line;
    }),
  );
  if (!alerts.length) el("log").textContent = "No alerts recorded";
  if (!jobs.length) el("runs").textContent = "No inspections recorded";
  await historyPlot();
}
async function connect() {
  await refresh();
  const stream = new EventSource("/api/live");
  let active;
  stream.onerror = () => {
    el("health").textContent = "Reconnecting…";
    el("start").disabled = true;
  };
  stream.onmessage = (e) => {
    const { health: h, latest: rows } = JSON.parse(e.data);
    el("mode").textContent = h.mode.toUpperCase();
    el("health").textContent =
      (h.broker ? "MQTT online" : "MQTT disconnected") + " · Rover " + h.robot;
    el("scenario").disabled = h.mode === "hardware" || !!h.active;
    el("start").disabled = !!h.active || !h.broker || h.robot !== "idle";
    el("stop").disabled = !h.active;
    el("job").textContent = h.active
      ? "Inspecting · " + h.active.slice(0, 8)
      : "No active inspection";
    if (rows.length) latest(rows[0]);
    if (active !== h.active) refresh();
    active = h.active;
  };
  setInterval(() => {
    if (active) refresh();
  }, 1000);
}
connect().catch((e) => (el("health").textContent = e.message));
