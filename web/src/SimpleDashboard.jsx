import React, { useMemo, useState } from "react";
import { friendlyTrust, friendlyVerdict, plainAirBand } from "./locations";

function fmtTimeIST(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString("en-IN", {
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
    timeZone: "Asia/Kolkata",
  });
}

function fmtShortDay(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "Asia/Kolkata",
  });
}

function hourIST(iso) {
  const s = new Date(iso).toLocaleString("en-US", {
    hour: "numeric",
    hour12: false,
    timeZone: "Asia/Kolkata",
  });
  return Number(s) % 24;
}

function barColor(score) {
  if (score <= 60) return "#16a34a";
  if (score <= 120) return "#d97706";
  if (score <= 250) return "#dc2626";
  return "#7f1d1d";
}

function scoreAnalogy(score) {
  if (score <= 30) return "Fresh air — like right after rain";
  if (score <= 60) return "Good — comfortable for full practice";
  if (score <= 120) return "Light haze — take extra water breaks";
  if (score <= 250) return "Heavy smog — train indoors instead";
  return "Severe smog — avoid outdoor exercise";
}

export function HeroVerdictCard({ data, lang, selectedGround, hours }) {
  const best = data?.best_slot;
  const isGlobal = Boolean(data?.is_global_fallback || data?.source === "cams_global");
  if (!best) return <div className="card">No forecast slot available.</div>;

  const vInfo = friendlyVerdict(best.verdict, lang);
  const trustInfo = friendlyTrust(best.confidence_label, lang);
  const airInfo = plainAirBand(best.pm25.q50);
  const score = Math.round(best.pm25.q50);
  const pinPct = Math.min(98, Math.max(2, (score / 320) * 100));

  const plainReason = isGlobal
    ? "Shown using the global CAMS weather-air forecast because this city is outside our trained Delhi-NCR area."
    : score <= 60
      ? "Air is clean enough for full outdoor cricket practice."
      : score <= 120
        ? "This is the cleanest stretch of the day — lighter than morning and evening smog."
        : "Smog stays heavy across the window, so this is simply the least polluted time.";

  return (
    <section className={`card hero ${vInfo.cls}`}>
      <div>
        <div className="hero-top">
          <span className="verdict-pill">
            <span>{vInfo.emoji}</span> {vInfo.pill}
          </span>
          <span className={`trust-pill ${trustInfo.cls}`}>{trustInfo.text}</span>
        </div>

        <p className="hero-label">
          {lang === "hi"
            ? `${selectedGround.name} पर सबसे अच्छा समय`
            : `Best ${hours}-hour window · ${selectedGround.name}`}
        </p>
        <p className="hero-time">
          {fmtTimeIST(best.start)} – {fmtTimeIST(best.end)} IST
        </p>
        <div className="hero-day">
          {fmtShortDay(best.start)} · {selectedGround.area}
          {selectedGround.distanceKm !== undefined ? ` · ${selectedGround.distanceKm.toFixed(1)} km from you` : ""}
        </div>

        {/* Easy Visual Air Score Gauge */}
        <div className="gauge-wrap">
          <div className="gauge-header">
            <span>
              Air Score: <strong style={{ color: airInfo.color }}>{score}</strong> ({airInfo.label})
            </span>
            <span style={{ fontSize: "0.75rem", color: "#475569" }}>Lower is cleaner ↓</span>
          </div>
          <div className="gauge-bar">
            <div className="gauge-pin" style={{ left: `${pinPct}%` }} title={`Score ${score}`} />
          </div>
          <div className="gauge-ticks">
            <span>0 Fresh</span>
            <span>60 Good</span>
            <span>120 Light</span>
            <span>250 Heavy</span>
            <span>320+ Severe</span>
          </div>
        </div>

        <p className="hero-msg">{scoreAnalogy(score)}</p>
      </div>

      <div className="hero-why">
        <strong>{lang === "hi" ? "यह समय क्यों?" : "Why this window?"}</strong> {plainReason}
      </div>
    </section>
  );
}

function SimpleHourlyChart({ hourly, bestSlot, lang }) {
  const [selected, setSelected] = useState(null);
  const bars = useMemo(() => hourly.filter((_, i) => i % 2 === 0).slice(0, 24), [hourly]);
  const maxY = useMemo(
    () => Math.max(180, Math.ceil(Math.max(...bars.map((r) => Number(r.q50 || 0))) / 50) * 50),
    [bars]
  );

  const w = 620;
  const h = 220;
  const padL = 36;
  const padR = 10;
  const padT = 14;
  const padB = 34;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;
  const step = innerW / Math.max(1, bars.length);
  const bw = Math.max(8, step * 0.68);
  const y = (val) => padT + innerH - (Math.min(maxY, Math.max(0, val)) / maxY) * innerH;

  const isInBest = (ts) => {
    if (!bestSlot) return false;
    const t = new Date(ts).getTime();
    return t >= new Date(bestSlot.start).getTime() && t < new Date(bestSlot.end).getTime();
  };

  return (
    <div>
      <div className="legend">
        <span><i className="swatch" style={{ background: "#16a34a" }} /> Safe (0–60)</span>
        <span><i className="swatch" style={{ background: "#d97706" }} /> Play Light (61–120)</span>
        <span><i className="swatch" style={{ background: "#dc2626" }} /> Skip (120+)</span>
        <span><i className="swatch" style={{ background: "transparent", border: "2px solid #0f4c5c" }} /> Best time</span>
      </div>

      <svg viewBox={`0 0 ${w} ${h}`} width="100%" role="img" aria-label="48-hour air quality bar chart">
        {[0, 60, 120, maxY].map((tick) => (
          <g key={tick}>
            <line x1={padL} y1={y(tick)} x2={w - padR} y2={y(tick)} stroke="#cbd5e1" strokeDasharray="3,3" strokeWidth="0.9" />
            <text x={padL - 6} y={y(tick) + 4} textAnchor="end" fontSize="10" fill="#475569">{tick}</text>
          </g>
        ))}

        {bars.map((r, i) => {
          const val = Number(r.q50);
          const bx = padL + i * step + (step - bw) / 2;
          const by = y(val);
          const bh = Math.max(4, padT + innerH - by);
          const highlighted = isInBest(r.ts) || selected?.ts === r.ts;
          return (
            <rect
              key={r.ts}
              x={bx}
              y={by}
              width={bw}
              height={bh}
              rx="4"
              fill={barColor(val)}
              opacity={highlighted ? 1 : 0.78}
              stroke={highlighted ? "#0f4c5c" : "none"}
              strokeWidth={highlighted ? 2.5 : 0}
              style={{ cursor: "pointer" }}
              onMouseEnter={() => setSelected(r)}
              onClick={() => setSelected(r)}
            />
          );
        })}

        {bars.map((r, i) => {
          if (i % 6 !== 0 && i !== bars.length - 1) return null;
          const cx = padL + i * step + step / 2;
          return (
            <text key={`lbl-${r.ts}`} x={cx} y={h - 14} textAnchor={i === 0 ? "start" : i === bars.length - 1 ? "end" : "middle"} fontSize="10" fill="#334155">
              {fmtShortDay(r.ts).split(",")[0]} {fmtTimeIST(r.ts).replace(":30 ", " ")}
            </text>
          );
        })}
      </svg>

      <div className="chart-tooltip">
        {selected ? (
          <>
            <strong>{fmtShortDay(selected.ts)}, {fmtTimeIST(selected.ts)} IST</strong> —{" "}
            <strong style={{ color: plainAirBand(selected.q50).color }}>
              {plainAirBand(selected.q50).label}
            </strong>{" "}
            (Score {Math.round(selected.q50)} · {scoreAnalogy(selected.q50)})
          </>
        ) : lang === "hi"
          ? "किसी भी बार को टैप करें — छोटी हरी बार = साफ़ हवा।"
          : "Tap or hover any bar to see air quality at that hour. Shorter bars = cleaner air."}
      </div>
    </div>
  );
}

function TimeOfDayChart({ hourly }) {
  const buckets = useMemo(() => {
    const defs = [
      { key: "morning", title: "Early Morning", range: "5 AM – 9 AM", hours: [5, 6, 7, 8, 9] },
      { key: "midday", title: "Late Morning", range: "10 AM – 1 PM", hours: [10, 11, 12, 13] },
      { key: "afternoon", title: "Afternoon", range: "2 PM – 5 PM", hours: [14, 15, 16, 17] },
      { key: "evening", title: "Evening", range: "6 PM – 8 PM", hours: [18, 19, 20] },
    ];
    const items = defs.map((d) => {
      const vals = hourly.filter((r) => d.hours.includes(hourIST(r.ts))).map((r) => Number(r.q50));
      const avg = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
      return { ...d, avg };
    }).filter((x) => x.avg !== null);
    const maxVal = Math.max(120, ...items.map((x) => x.avg));
    return items.map((x) => ({ ...x, pct: Math.min(100, (x.avg / maxVal) * 100) }));
  }, [hourly]);

  const bestKey = buckets.length ? [...buckets].sort((a, b) => a.avg - b.avg)[0].key : null;

  return (
    <div className="tod-list">
      {buckets.map((b) => (
        <div className="tod-row" key={b.key}>
          <div className="tod-label">
            <strong>{b.title} {b.key === bestKey ? "★" : ""}</strong>
            <span>{b.range}</span>
          </div>
          <div className="tod-track">
            <div className="tod-fill" style={{ width: `${b.pct}%`, background: barColor(b.avg) }} />
          </div>
          <div className="tod-val" style={{ color: barColor(b.avg) }}>
            {Math.round(b.avg)}
          </div>
        </div>
      ))}
    </div>
  );
}

function DayComparisonStrip({ hourly }) {
  const days = useMemo(() => {
    const map = {};
    for (const r of hourly) {
      const d = fmtShortDay(r.ts);
      const hr = hourIST(r.ts);
      if (hr < 5 || hr > 19) continue;
      if (!map[d]) map[d] = [];
      map[d].push(Number(r.q50));
    }
    return Object.entries(map).slice(0, 2).map(([label, vals]) => ({
      label,
      best: Math.min(...vals),
      avg: vals.reduce((a, b) => a + b, 0) / vals.length,
    }));
  }, [hourly]);

  if (days.length < 2) return null;
  return (
    <div className="compare-days" style={{ marginTop: 14 }}>
      {days.map((d) => {
        const b = plainAirBand(d.best);
        return (
          <div className="day-card" key={d.label}>
            <strong>{d.label}</strong>
            <span>Best: <strong style={{ color: b.color }}>{Math.round(d.best)}</strong> ({b.label})</span>
            <br />
            <span>Daytime avg: {Math.round(d.avg)}</span>
          </div>
        );
      })}
    </div>
  );
}

export default function SimpleDashboard({
  data,
  lang,
  selectedGround,
  nearbyGrounds,
  onSelectGround,
  nearbySummaries,
  day,
  onOpenTech,
}) {
  const best = data?.best_slot;
  const isGlobal = Boolean(data?.is_global_fallback || data?.source === "cams_global");

  const bestPickId = useMemo(() => {
    const scored = nearbyGrounds
      .map((g) => ({ id: g.id, q50: nearbySummaries[g.id]?.q50 }))
      .filter((x) => x.q50 !== undefined);
    if (!scored.length) return nearbyGrounds[0]?.id;
    scored.sort((a, b) => a.q50 - b.q50);
    return scored[0].id;
  }, [nearbyGrounds, nearbySummaries]);

  return (
    <>
      {/* Analytics Row: 48h Bar Chart + Morning vs Afternoon Breakdown */}
      <div className="dash-grid cols-wide-left">
        {data.hourly?.length > 0 && (
          <section className="card">
            <h2 className="section-title">
              {lang === "hi" ? "अगले 48 घंटों की हवा (आसान चार्ट)" : "Next 48 Hours — Hourly Outlook"}
            </h2>
            <p className="section-sub">
              {lang === "hi"
                ? `चुना गया दिन: ${day === "today" ? "आज" : "कल"} · छोटी हरी बार सबसे साफ़ हवा दिखाती है।`
                : `Shorter green bars = cleaner air to play. Taller red bars = heavier smog.`}
            </p>
            <SimpleHourlyChart hourly={data.hourly} bestSlot={best} lang={lang} />
          </section>
        )}

        {data.hourly?.length > 0 && (
          <section className="card">
            <h2 className="section-title">
              {lang === "hi" ? "सुबह vs दोपहर vs शाम" : "Best Part of the Day (★ = Cleanest)"}
            </h2>
            <p className="section-sub">
              Average air score during each part of the day — lower number means easier breathing.
            </p>
            <TimeOfDayChart hourly={data.hourly} />
            <DayComparisonStrip hourly={data.hourly} />
          </section>
        )}
      </div>

      {/* Bottom Row: Nearby Grounds (Delhi-NCR & Major Indian Cities) + Easy Units & Score Guide */}
      <div className={`dash-grid ${nearbyGrounds.length > 0 ? "cols-2" : ""}`}>
        {nearbyGrounds.length > 0 && (
          <section className="card">
            <h2 className="section-title">
              {lang === "hi" ? "आपके पास के क्रिकेट मैदान" : "Cricket grounds nearest to you"}
            </h2>
            <p className="section-sub">
              {isGlobal
                ? "Real stadiums near this city (city-level CAMS ~45 km grid — grounds in the same city share the regional forecast)."
                : "Tap any ground to load its own live air-quality forecast and trust badge."}
            </p>
            <div className="grounds-grid">
              {nearbyGrounds.map((g) => {
                const sum = nearbySummaries[g.id];
                const gv = sum ? friendlyVerdict(sum.verdict, lang) : null;
                const isBest = g.id === bestPickId && Boolean(sum) && !isGlobal;
                return (
                  <button
                    key={g.id}
                    className={`ground-chip ${g.id === selectedGround.id ? "selected" : ""}`}
                    onClick={() => onSelectGround(g)}
                  >
                    {isBest && <span className="rec-badge">{lang === "hi" ? "सबसे साफ़" : "Cleanest nearby"}</span>}
                    {isGlobal && <span className="rec-badge" style={{ background: "#1e40af" }}>City CAMS</span>}
                    <div className="g-id">
                      <span>{g.shortName}</span>
                      {gv && <span className={`mini-pill ${gv.cls}`}>{gv.pill.split(" ")[0]}</span>}
                    </div>
                    <div className="g-pm">{sum ? plainAirBand(sum.q50).label : "Tap to check"}</div>
                    <div className="g-sub">
                      {g.distanceKm.toFixed(1)} km · {sum ? `Score ${Math.round(sum.q50)}` : g.area}
                    </div>
                  </button>
                );
              })}
            </div>
          </section>
        )}

        <section className="card">
          <h2 className="section-title">
            {lang === "hi" ? "स्कोर और रंगों की आसान गाइड" : "What Do These Numbers Mean? (Easy Guide)"}
          </h2>
          <p className="section-sub">
            We show a simple <strong>Air Score</strong> (lower is better). No science degree needed:
          </p>
          <div className="guide-list">
            <div className="guide-row go">
              <span className="guide-dot" />
              <div><strong>0–60 · Safe to Play</strong> — Fresh to good air. Fine for full cricket &amp; sprints.</div>
            </div>
            <div className="guide-row light">
              <span className="guide-dot" />
              <div><strong>61–120 · Play Light</strong> — Mild/moderate haze. Keep drills shorter &amp; take water breaks.</div>
            </div>
            <div className="guide-row avoid">
              <span className="guide-dot" />
              <div><strong>121–250 · Skip Outdoor</strong> — Heavy smog. Better to train indoors or reschedule.</div>
            </div>
            <div className="guide-row severe">
              <span className="guide-dot" />
              <div><strong>250+ · Severe Smog</strong> — Stay indoors; avoid outdoor heavy breathing.</div>
            </div>
          </div>
          <p style={{ fontSize: "0.75rem", color: "#64748b", marginBottom: 0, marginTop: 9 }}>
            <em>Technical note:</em> Our "Air Score" is the amount of tiny invisible dust/smoke particles (<strong>PM2.5</strong>, measured in &micro;g/m&sup3;) floating in the air.
          </p>
        </section>
      </div>

      <div className="tech-cta">
        <span>
          {lang === "hi"
            ? "मॉडल के आँकड़े, F1/ROC-AUC, सेंसर वज़न और सटीकता देखना चाहते हैं?"
            : "Judge, coach, or engineer? Switch to Tech Details for uncertainty bands, Precision/Recall/F1, ROC-AUC, sensor weights & ablation."}
        </span>
        <button onClick={onOpenTech}>
          {lang === "hi" ? "तकनीकी डैशबोर्ड →" : "Open Tech Details →"}
        </button>
      </div>
    </>
  );
}
