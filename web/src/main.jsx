import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const API_URL = (import.meta.env.VITE_API_URL || "https://313bj7zjoc.execute-api.ap-south-1.amazonaws.com").replace(/\/$/, "");

const GROUNDS = [
  { id: "A", en: "Ground A — Sonipat Campus", hi: "मैदान A — सोनीपत कैंपस" },
  { id: "B", en: "Ground B — North Delhi / DTU", hi: "मैदान B — उत्तरी दिल्ली / DTU" },
  { id: "C", en: "Ground C — Narela–Alipur", hi: "मैदान C — नरेला–अलीपुर" },
];

const COPY = {
  en: {
    title: "Clear Air Window",
    updated: (m) => `Forecast updated ${m < 60 ? `${m} min` : `${(m / 60).toFixed(1)} h`} ago · IST`,
    ground: "Practice ground",
    duration: "Session length",
    day: "Day",
    today: "Today",
    tomorrow: "Tomorrow",
    bestTitle: "Best practice window",
    pmExplain: "Fine particles (PM2.5)",
    expectedRange: (q10, q50, q90) => `Expected PM2.5: ${q50} µg/m³ (likely ${q10}–${q90})`,
    chartTitle: "48-hour forecast range (PM2.5, µg/m³)",
    chartHint: "Hover or tap any point on the chart to inspect values.",
    compareTitle: "Compare all 3 grounds",
    altsTitle: "Next best windows at this ground",
    stationsTitle: "Nearby monitoring stations",
    whyTitle: "Why this recommendation? (Model proof)",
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
    updated: (m) => `${m < 60 ? `${m} मिनट` : `${(m / 60).toFixed(1)} घंटे`} पहले अपडेट · IST`,
    ground: "प्रैक्टिस मैदान",
    duration: "सत्र अवधि",
    day: "दिन",
    today: "आज",
    tomorrow: "कल",
    bestTitle: "सबसे सुरक्षित समय",
    pmExplain: "सूक्ष्म कण (PM2.5)",
    expectedRange: (q10, q50, q90) => `अनुमानित PM2.5: ${q50} µg/m³ (संभावित ${q10}–${q90})`,
    chartTitle: "48 घंटे का पूर्वानुमान (PM2.5, µg/m³)",
    chartHint: "मान देखने के लिए चार्ट पर किसी बिंदु पर टैप करें।",
    compareTitle: "तीनों मैदानों की तुलना",
    altsTitle: "इस मैदान पर अन्य बेहतर समय",
    stationsTitle: "नज़दीकी मॉनिटरिंग स्टेशन",
    whyTitle: "यह सुझाव क्यों? (मॉडल प्रमाण)",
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
  return new Date(iso).toLocaleTimeString("en-IN", {
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
    timeZone: "Asia/Kolkata",
  });
}

function fmtDateIST(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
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
  const w = 560;
  const h = 210;
  const padL = 38;
  const padR = 14;
  const padT = 14;
  const padB = 30;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;

  const maxY = useMemo(() => {
    const peak = Math.max(150, ...hourly.map((r) => Number(r.q90 || r.q50 || 0)));
    return Math.ceil(peak / 50) * 50;
  }, [hourly]);

  const x = (i) => padL + (hourly.length > 1 ? (i / (hourly.length - 1)) * innerW : 0);
  const y = (val) => padT + innerH - (Math.min(maxY, Math.max(0, Number(val))) / maxY) * innerH;

  const medianPath = hourly.map((r, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(r.q50).toFixed(1)}`).join(" ");
  const bandUpper = hourly.map((r, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(r.q90).toFixed(1)}`).join(" ");
  const bandLower = [...hourly]
    .reverse()
    .map((r, idx) => `L${x(hourly.length - 1 - idx).toFixed(1)},${y(r.q10).toFixed(1)}`)
    .join(" ");
  const bandPath = hourly.length ? `${bandUpper} ${bandLower} Z` : "";

  const bands = [
    { from: 0, to: 60, color: "#dcfce7" },
    { from: 60, to: 120, color: "#fef9c3" },
    { from: 120, to: 250, color: "#ffedd5" },
    { from: 250, to: maxY, color: "#fee2e2" },
  ];

  const bestStartIdx = bestSlot ? hourly.findIndex((r) => r.ts === bestSlot.start) : -1;
  const bestEndIdx = bestSlot ? hourly.findIndex((r) => r.ts >= bestSlot.end) : -1;

  return (
    <div>
      <div className="legend">
        <span><i className="swatch" style={{ background: "#0f4c5c" }} /> Median (q50)</span>
        <span><i className="swatch" style={{ background: "rgba(15,76,92,0.28)" }} /> 10th–90th range</span>
        <span><i className="swatch" style={{ background: "#dcfce7", border: "1px solid #86efac" }} /> ≤60 Go</span>
        <span><i className="swatch" style={{ background: "#fef9c3", border: "1px solid #fde047" }} /> 61–120 Light</span>
        <span><i className="swatch" style={{ background: "#ffedd5", border: "1px solid #fdba74" }} /> &gt;120 Avoid</span>
      </div>
      <svg viewBox={`0 0 ${w} ${h}`} width="100%" role="img" aria-label="48-hour PM2.5 quantile range chart">
        {bands.map((b) => {
          const yTop = y(Math.min(b.to, maxY));
          const yBot = y(b.from);
          if (yBot <= yTop) return null;
          return <rect key={b.from} x={padL} y={yTop} width={innerW} height={yBot - yTop} fill={b.color} opacity="0.68" />;
        })}
        {bestStartIdx >= 0 && (
          <rect
            x={x(bestStartIdx)}
            y={padT}
            width={Math.max(
              14,
              (bestEndIdx >= 0 ? x(bestEndIdx) : x(Math.min(hourly.length - 1, bestStartIdx + 2))) - x(bestStartIdx)
            )}
            height={innerH}
            fill="#0f4c5c"
            opacity="0.18"
            stroke="#0f4c5c"
            strokeDasharray="3,2"
            strokeWidth="1"
          />
        )}
        {bandPath && <path d={bandPath} fill="#0f4c5c" opacity="0.22" />}
        {medianPath && <path d={medianPath} fill="none" stroke="#0f4c5c" strokeWidth="2.4" strokeLinejoin="round" />}
        {[0, 60, 120, maxY].map((tick) => (
          <g key={tick}>
            <line x1={padL} y1={y(tick)} x2={w - padR} y2={y(tick)} stroke="#94a3b8" strokeDasharray="3,3" strokeWidth="0.7" />
            <text x={padL - 6} y={y(tick) + 4} textAnchor="end" fontSize="10" fill="#334155">{tick}</text>
          </g>
        ))}
        {hourly.map((r, i) => (
          <circle
            key={r.ts}
            cx={x(i)}
            cy={y(r.q50)}
            r={selected?.ts === r.ts ? 5 : 9}
            fill={selected?.ts === r.ts ? "#0f4c5c" : "transparent"}
            style={{ cursor: "pointer" }}
            onMouseEnter={() => setSelected(r)}
            onClick={() => setSelected(r)}
          />
        ))}
        {[0, Math.floor(hourly.length / 2), hourly.length - 1]
          .filter((v, i, a) => v >= 0 && v < hourly.length && a.indexOf(v) === i)
          .map((i) => (
            <text
              key={i}
              x={x(i)}
              y={h - 8}
              textAnchor={i === 0 ? "start" : i === hourly.length - 1 ? "end" : "middle"}
              fontSize="10"
              fill="#334155"
            >
              {fmtDateIST(hourly[i].ts)} {fmtTimeIST(hourly[i].ts)}
            </text>
          ))}
      </svg>
      <div className="chart-tooltip">
        {selected
          ? `${fmtDateIST(selected.ts)}, ${fmtTimeIST(selected.ts)} IST — Median ${Math.round(selected.q50)} µg/m³ (range ${Math.round(selected.q10)}–${Math.round(selected.q90)})`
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
      const res = await fetch(`${API_URL}/forecast?ground=${encodeURIComponent(ground)}&hours=${hours}&day=${day}`);
      if (!res.ok) throw new Error(`API returned HTTP ${res.status}`);
      setData(await res.json());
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
  const otherGrounds = data?.other_grounds || [];
  const otherSlots = data?.other_slots || [];
  const proof = data?.model_proof;
  const isStale = Boolean(data?.source === "cams_fallback" || data?.stale);

  return (
    <main className="app">
      <header className="header">
        <div className="brand-row">
          <div className="logo-dot">AQ</div>
          <div>
            <h1>{t.title}</h1>
            <p className="updated">{ageMin !== null ? t.updated(ageMin) : t.pmExplain}</p>
          </div>
        </div>
        <button className="lang-btn" onClick={() => setLang(lang === "en" ? "hi" : "en")}>
          {lang === "en" ? "हिन्दी" : "EN"}
        </button>
      </header>

      <section className="card controls">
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
          <div className="skeleton" style={{ height: 210 }} />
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
                  {best.confidence_label} confidence ({Number(best.confidence).toFixed(2)})
                </span>
              </div>
              <p className="hero-label">{t.bestTitle} · {hours}h slot</p>
              <p className="hero-time">
                {fmtTimeIST(best.start)} – {fmtTimeIST(best.end)} IST
              </p>
              <div className="hero-day">{fmtDateIST(best.start)}</div>
              <p className="hero-pm">
                {t.expectedRange(Math.round(best.pm25.q10), Math.round(best.pm25.q50), Math.round(best.pm25.q90))}
              </p>
              <p className="hero-msg">{best.message}</p>
            </section>
          )}

          {otherGrounds.length > 0 && (
            <section className="card">
              <h2 className="section-title">{t.compareTitle}</h2>
              <div className="grounds-grid">
                {otherGrounds.map((g) => (
                  <button
                    key={g.ground_id}
                    className={`ground-chip ${g.ground_id === ground ? "selected" : ""}`}
                    onClick={() => setGround(g.ground_id)}
                  >
                    <div className="g-id">
                      <span>Ground {g.ground_id}</span>
                      <span className={`mini-pill ${verdictClass(g.verdict)}`}>
                        {g.verdict.split(" ")[0]}
                      </span>
                    </div>
                    <div className="g-pm">{Math.round(g.q50)} µg/m³</div>
                    <div className="g-sub">
                      {fmtTimeIST(g.start)} · conf {Number(g.confidence).toFixed(2)}
                      {g.is_tied ? " · tied" : ""}
                    </div>
                  </button>
                ))}
              </div>
            </section>
          )}

          {data.hourly?.length > 0 && (
            <section className="card">
              <h2 className="section-title">{t.chartTitle}</h2>
              <RangeChart hourly={data.hourly} bestSlot={best} hint={t.chartHint} />
            </section>
          )}

          {otherSlots.length > 0 && (
            <section className="card">
              <h2 className="section-title">{t.altsTitle}</h2>
              {otherSlots.map((s) => (
                <div className="alt-slot" key={s.start}>
                  <div>
                    <strong>{fmtDateIST(s.start)}, {fmtTimeIST(s.start)} – {fmtTimeIST(s.end)}</strong>
                    <div style={{ fontSize: "0.78rem", color: "#64748b" }}>{s.message}</div>
                  </div>
                  <div style={{ textAlign: "right", flexShrink: 0 }}>
                    <span className={`mini-pill ${verdictClass(s.verdict)}`}>{s.verdict}</span>
                    <div style={{ fontWeight: 700, marginTop: 2 }}>{Math.round(s.pm25.q50)} µg/m³</div>
                  </div>
                </div>
              ))}
            </section>
          )}

          <section className="card">
            <h2 className="section-title">{t.stationsTitle}</h2>
            {stations.map((s) => (
              <div className={`station-row ${s.stale ? "stale" : ""}`} key={s.station_id}>
                <div>
                  <strong>{s.name || s.station_id}</strong>
                  <div style={{ fontSize: "0.78rem", color: "#64748b" }}>
                    {s.station_id} · {Number(s.distance_km).toFixed(1)} km ·{" "}
                    {s.age_minutes !== null && s.age_minutes !== undefined
                      ? `${s.age_minutes} min old`
                      : "age unknown"}
                    {s.stale ? " (stale)" : ""}
                  </div>
                </div>
                <div className="wt-col">
                  <strong>wt {Number(s.weight).toFixed(2)}</strong>
                  <div className="wt-bar">
                    <div className="wt-fill" style={{ width: `${Math.min(100, Math.round(Number(s.weight) * 100))}%` }} />
                  </div>
                </div>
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
                <p style={{ marginTop: 0, color: "#0f172a" }}>{best?.reason}</p>
                <p><strong>{t.modelVersion}:</strong> {data.model_version || "unknown"}</p>
                {data.baseline_note && <p><strong>Proof:</strong> {data.baseline_note}</p>}
                {proof?.rows && (
                  <table className="proof-table">
                    <thead>
                      <tr>
                        <th>Model (MAE µg/m³)</th>
                        <th>6h</th>
                        <th>12h</th>
                        <th>24h</th>
                        <th>48h</th>
                        <th>Cov80</th>
                      </tr>
                    </thead>
                    <tbody>
                      {proof.rows.map((r) => (
                        <tr key={r.model} className={r.model.includes("active") ? "highlight" : ""}>
                          <td>{r.model}</td>
                          <td>{r.h6.toFixed(1)}</td>
                          <td>{r.h12.toFixed(1)}</td>
                          <td>{r.h24.toFixed(1)}</td>
                          <td>{r.h48.toFixed(1)}</td>
                          <td>{r.cov24 ? `${r.cov24.toFixed(1)}%` : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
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
