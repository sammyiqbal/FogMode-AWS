import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const API_URL = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

const GROUNDS = [
  { id: "A", en: "Ground A — Sonipat Campus", hi: "मैदान A — सोनीपत कैंपस" },
  { id: "B", en: "Ground B — North Delhi / DTU", hi: "मैदान B — उत्तरी दिल्ली / DTU" },
  { id: "C", en: "Ground C — Narela–Alipur", hi: "मैदान C — नरेला–अलीपुर" },
];

const COPY = {
  en: {
    title: "Clear Air Window",
    updated: (m) => `updated ${m} min ago (IST)`,
    ground: "Practice ground",
    duration: "Session length",
    day: "Day",
    today: "Today",
    tomorrow: "Tomorrow",
    bestTitle: "Best practice window",
    pmExplain: "Fine particles (PM2.5)",
    expectedRange: (q10, q50, q90) => `Expected PM2.5: ${q50} µg/m³ (likely ${q10}–${q90})`,
    chartTitle: "48-hour forecast range (PM2.5, µg/m³)",
    chartHint: "Tap any point on the chart to inspect values.",
    stationsTitle: "Nearby monitoring stations",
    whyTitle: "Why this recommendation?",
    modelVersion: "Model version",
    retry: "Retry",
    empty: "No monitoring stations found for this ground.",
    stale: "Readings are over 6 hours old — showing labelled CAMS model fallback.",
    disclaimer:
      "These thresholds (Go / Light session / Avoid) are design choices for a practice planner, not medical advice. CPCB AQI bands are officially defined for 24-hour averages; hourly bands are an approximation.",
    credits: "Data credits: OpenAQ and its providers · Open-Meteo (CC BY 4.0) · CAMS · NASA FIRMS",
  },
  hi: {
    title: "क्लियर एयर विंडो",
    updated: (m) => `${m} मिनट पहले अपडेट (IST)`,
    ground: "प्रैक्टिस मैदान",
    duration: "सत्र अवधि",
    day: "दिन",
    today: "आज",
    tomorrow: "कल",
    bestTitle: "सबसे सुरक्षित समय",
    pmExplain: "सूक्ष्म कण (PM2.5)",
    expectedRange: (q10, q50, q90) => `अनुमानित PM2.5: ${q50} µg/m³ (संभावित ${q10}–${q90})`,
    chartTitle: "48 घंटे का पूर्वानुमान (PM2.5, µg/m³)",
    chartHint: "मान देखने के लिए चार्ट पर किसी बिंदु को टैप करें।",
    stationsTitle: "नज़दीकी मॉनिटरिंग स्टेशन",
    whyTitle: "यह सुझाव क्यों?",
    modelVersion: "मॉडल संस्करण",
    retry: "पुनः प्रयास करें",
    empty: "इस मैदान के लिए कोई स्टेशन नहीं मिला।",
    stale: "रीडिंग 6 घंटे से पुरानी है — CAMS मॉडल पूर्वानुमान दिखाया जा रहा है।",
    disclaimer:
      "ये सीमाएँ प्रैक्टिस योजना के लिए हैं, चिकित्सीय सलाह नहीं। CPCB बैंड 24 घंटे के औसत के लिए हैं; प्रति घंटा उपयोग एक अनुमान है।",
    credits: "डेटा स्रोत: OpenAQ एवं प्रदाता · Open-Meteo (CC BY 4.0) · CAMS · NASA FIRMS",
  },
};

function fmtTimeIST(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleTimeString("en-IN", {
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
    timeZone: "Asia/Kolkata",
  });
}

function verdictClass(verdict) {
  const v = (verdict || "").toLowerCase();
  if (v === "go") return "go";
  if (v.includes("light")) return "light";
  return "avoid";
}

function RangeChart({ hourly, bestSlot, hint }) {
  const [selected, setSelected] = useState(null);
  const w = 520;
  const h = 190;
  const padL = 36;
  const padR = 12;
  const padT = 12;
  const padB = 26;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;

  const maxY = useMemo(() => {
    const peak = Math.max(150, ...hourly.map((r) => Number(r.q90 || r.q50 || 0)));
    return Math.ceil(peak / 50) * 50;
  }, [hourly]);

  const x = (i) => padL + (hourly.length > 1 ? (i / (hourly.length - 1)) * innerW : 0);
  const y = (val) => padT + innerH - Math.min(maxY, Math.max(0, Number(val))) / maxY * innerH;

  const medianPath = hourly.map((r, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(r.q50).toFixed(1)}`).join(" ");
  const bandUpper = hourly.map((r, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(r.q90).toFixed(1)}`).join(" ");
  const bandLower = [...hourly].reverse().map((r, idx) => {
    const i = hourly.length - 1 - idx;
    return `L${x(i).toFixed(1)},${y(r.q10).toFixed(1)}`;
  }).join(" ");
  const bandPath = hourly.length ? `${bandUpper} ${bandLower} Z` : "";

  const bands = [
    { from: 0, to: 60, color: "#dcfce7" },
    { from: 60, to: 120, color: "#fef9c3" },
    { from: 120, to: 250, color: "#ffedd5" },
    { from: 250, to: maxY, color: "#fee2e2" },
  ];

  // Highlight best slot
  const bestStartIdx = bestSlot ? hourly.findIndex((r) => r.ts === bestSlot.start) : -1;
  const bestEndIdx = bestSlot ? hourly.findIndex((r) => r.ts >= bestSlot.end) : -1;

  return (
    <div>
      <svg viewBox={`0 0 ${w} ${h}`} width="100%" role="img" aria-label="48-hour PM2.5 quantile range chart">
        {bands.map((b) => {
          const yTop = y(Math.min(b.to, maxY));
          const yBot = y(b.from);
          if (yBot <= yTop) return null;
          return <rect key={b.from} x={padL} y={yTop} width={innerW} height={yBot - yTop} fill={b.color} opacity="0.65" />;
        })}
        {bestStartIdx >= 0 && (
          <rect
            x={x(bestStartIdx)}
            y={padT}
            width={Math.max(12, (bestEndIdx >= 0 ? x(bestEndIdx) : x(Math.min(hourly.length - 1, bestStartIdx + 2))) - x(bestStartIdx))}
            height={innerH}
            fill="#0f4c5c"
            opacity="0.16"
          />
        )}
        {bandPath && <path d={bandPath} fill="#0f4c5c" opacity="0.22" />}
        {medianPath && <path d={medianPath} fill="none" stroke="#0f4c5c" strokeWidth="2.4" />}
        {[0, 60, 120, maxY].map((tick) => (
          <g key={tick}>
            <line x1={padL} y1={y(tick)} x2={w - padR} y2={y(tick)} stroke="#cbd5e1" strokeDasharray="3,3" strokeWidth="0.8" />
            <text x={padL - 5} y={y(tick) + 4} textAnchor="end" fontSize="10" fill="#4b5563">{tick}</text>
          </g>
        ))}
        {hourly.map((r, i) => (
          <circle
            key={r.ts}
            cx={x(i)}
            cy={y(r.q50)}
            r={selected?.ts === r.ts ? 5.5 : 8}
            fill={selected?.ts === r.ts ? "#0f4c5c" : "transparent"}
            style={{ cursor: "pointer" }}
            onClick={() => setSelected(r)}
          />
        ))}
        {[0, Math.floor(hourly.length / 2), hourly.length - 1].filter((v, i, a) => v >= 0 && v < hourly.length && a.indexOf(v) === i).map((i) => (
          <text key={i} x={x(i)} y={h - 6} textAnchor={i === 0 ? "start" : i === hourly.length - 1 ? "end" : "middle"} fontSize="10" fill="#4b5563">
            {fmtTimeIST(hourly[i].ts)}
          </text>
        ))}
      </svg>
      <div className="chart-tooltip">
        {selected
          ? `${fmtTimeIST(selected.ts)} IST · Median ${Math.round(selected.q50)} µg/m³ (range ${Math.round(selected.q10)}–${Math.round(selected.q90)})`
          : hint}
      </div>
    </div>
  );
}

function App() {
  const [lang, setLang] = useState(() => localStorage.getItem("caw_lang") || "en");
  const [ground, setGround] = useState(() => localStorage.getItem("caw_ground") || "A");
  const [hours, setHours] = useState(() => Number(localStorage.getItem("caw_hours") || 2));
  const [day, setDay] = useState(() => localStorage.getItem("caw_day") || "today");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const t = COPY[lang];

  useEffect(() => { localStorage.setItem("caw_lang", lang); }, [lang]);
  useEffect(() => { localStorage.setItem("caw_ground", ground); }, [ground]);
  useEffect(() => { localStorage.setItem("caw_hours", String(hours)); }, [hours]);
  useEffect(() => { localStorage.setItem("caw_day", day); }, [day]);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      if (!API_URL) throw new Error("API URL not configured (VITE_API_URL).");
      const res = await fetch(`${API_URL}/forecast?ground=${encodeURIComponent(ground)}&hours=${hours}&day=${day}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = await res.json();
      setData(json);
    } catch (e) {
      setError(e.message || "Could not load forecast.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [ground, hours, day]);

  const ageMin = data?.issued_at
    ? Math.max(0, Math.round((Date.now() - new Date(data.issued_at).getTime()) / 60000))
    : null;
  const best = data?.best_slot;
  const stations = data?.stations || [];
  const isStale = Boolean(data?.source === "cams_fallback" || data?.stale);

  return (
    <main className="app">
      <header className="header">
        <div>
          <h1>{t.title}</h1>
          <p className="updated">{ageMin !== null ? t.updated(ageMin) : t.pmExplain}</p>
        </div>
        <button className="lang-btn" onClick={() => setLang(lang === "en" ? "hi" : "en")}>
          {lang === "en" ? "हिन्दी" : "EN"}
        </button>
      </header>

      <section className="controls">
        <div>
          <label htmlFor="ground-select">{t.ground}</label>
          <select id="ground-select" value={ground} onChange={(e) => setGround(e.target.value)}>
            {GROUNDS.map((g) => (
              <option key={g.id} value={g.id}>{g[lang]}</option>
            ))}
          </select>
        </div>
        <div className="row-2">
          <div>
            <label>{t.duration}</label>
            <div className="seg">
              {[1, 2, 3].map((d) => (
                <button key={d} className={hours === d ? "active" : ""} onClick={() => setHours(d)}>{d}h</button>
              ))}
            </div>
          </div>
          <div>
            <label>{t.day}</label>
            <div className="seg">
              <button className={day === "today" ? "active" : ""} onClick={() => setDay("today")}>{t.today}</button>
              <button className={day === "tomorrow" ? "active" : ""} onClick={() => setDay("tomorrow")}>{t.tomorrow}</button>
            </div>
          </div>
        </div>
      </section>

      {isStale && <div className="banner">{t.stale}</div>}
      {error && (
        <div className="banner error">
          <span>{error}</span>
          <button onClick={load}>{t.retry}</button>
        </div>
      )}

      {loading ? (
        <>
          <div className="skeleton" />
          <div className="skeleton" style={{ height: 190 }} />
        </>
      ) : !data || stations.length === 0 ? (
        <div className="card">{t.empty}</div>
      ) : (
        <>
          {best && (
            <section className={`card hero ${verdictClass(best.verdict)}`}>
              <div className="hero-top">
                <span className="verdict-pill">{best.verdict}</span>
                <span className="conf-tag">
                  {best.confidence_label || (best.confidence >= 0.7 ? "High" : best.confidence >= 0.4 ? "Medium" : "Low")} confidence ({Number(best.confidence).toFixed(2)})
                </span>
              </div>
              <p className="hero-time">
                {fmtTimeIST(best.start)} – {fmtTimeIST(best.end)} IST
              </p>
              <p className="hero-pm">
                {t.expectedRange(Math.round(best.pm25.q10), Math.round(best.pm25.q50), Math.round(best.pm25.q90))}
              </p>
              <p className="hero-msg">{best.message}</p>
            </section>
          )}

          {data.hourly?.length > 0 && (
            <section className="card">
              <h2 className="section-title">{t.chartTitle}</h2>
              <RangeChart hourly={data.hourly} bestSlot={best} hint={t.chartHint} />
            </section>
          )}

          <section className="card">
            <h2 className="section-title">{t.stationsTitle}</h2>
            {stations.map((s) => (
              <div className={`station-row ${s.stale ? "stale" : ""}`} key={s.station_id}>
                <div>
                  <strong>{s.station_id}</strong> · {Number(s.distance_km).toFixed(1)} km
                  <div style={{ fontSize: "0.78rem", color: "#6b7280" }}>
                    {s.age_minutes !== null && s.age_minutes !== undefined ? `${s.age_minutes} min old` : "age unknown"}
                  </div>
                </div>
                <div style={{ fontWeight: 700 }}>wt {Number(s.weight).toFixed(2)}</div>
              </div>
            ))}
          </section>

          <section className="card">
            <button className="drawer-btn" onClick={() => setDrawerOpen(!drawerOpen)} aria-expanded={drawerOpen}>
              <span>{t.whyTitle}</span>
              <span>{drawerOpen ? "−" : "+"}</span>
            </button>
            {drawerOpen && (
              <div className="drawer-body">
                <p style={{ marginTop: 0, color: "#111827" }}>{best?.reason}</p>
                <p><strong>{t.modelVersion}:</strong> {data.model_version || "unknown"}</p>
                {data.baseline_note && <p>{data.baseline_note}</p>}
              </div>
            )}
          </section>
        </>
      )}

      <footer className="footer">
        <p>{t.disclaimer}</p>
        <p>{t.credits}</p>
        <p><a href="https://github.com/sammyiqbal/FogMode-AWS" target="_blank" rel="noreferrer">GitHub Repository</a></p>
      </footer>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
