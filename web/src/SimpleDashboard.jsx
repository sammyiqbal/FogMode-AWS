import React, { useMemo, useState } from "react";
import {
  friendlyTrust,
  friendlyVerdict,
  plainAirBand,
} from "./locations";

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

function barColor(pm25) {
  if (pm25 <= 60) return "#16a34a";
  if (pm25 <= 120) return "#d97706";
  return "#dc2626";
}

function SimpleHourlyChart({ hourly, bestSlot, lang }) {
  const [selected, setSelected] = useState(null);
  const bars = useMemo(() => hourly.filter((_, i) => i % 2 === 0).slice(0, 24), [hourly]);
  const maxY = useMemo(
    () => Math.max(180, Math.ceil(Math.max(...bars.map((r) => Number(r.q50 || 0))) / 50) * 50),
    [bars]
  );

  const w = 600;
  const h = 210;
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
        <span><i className="swatch" style={{ background: "#16a34a" }} /> {lang === "hi" ? "अच्छी हवा (Safe)" : "Clean / Safe (0–60)"}</span>
        <span><i className="swatch" style={{ background: "#d97706" }} /> {lang === "hi" ? "हल्का स्मॉग (Light)" : "Light Smog (61–120)"}</span>
        <span><i className="swatch" style={{ background: "#dc2626" }} /> {lang === "hi" ? "घना स्मॉग (Skip)" : "Heavy Smog (120+)"}</span>
        <span><i className="swatch" style={{ background: "transparent", border: "2px solid #0f4c5c" }} /> {lang === "hi" ? "सुझाया गया समय" : "Best window"}</span>
      </div>

      <svg viewBox={`0 0 ${w} ${h}`} width="100%" role="img" aria-label="Simple 48-hour air quality bar chart">
        {[0, 60, 120, maxY].map((tick) => (
          <g key={tick}>
            <line x1={padL} y1={y(tick)} x2={w - padR} y2={y(tick)} stroke="#cbd5e1" strokeDasharray="3,3" strokeWidth="0.9" />
            <text x={padL - 6} y={y(tick) + 4} textAnchor="end" fontSize="10" fill="#475569">
              {tick}
            </text>
          </g>
        ))}

        {bars.map((r, i) => {
          const val = Number(r.q50);
          const bx = padL + i * step + (step - bw) / 2;
          const by = y(val);
          const bh = Math.max(4, padT + innerH - by);
          const highlighted = isInBest(r.ts) || selected?.ts === r.ts;
          return (
            <g key={r.ts} style={{ cursor: "pointer" }} onMouseEnter={() => setSelected(r)} onClick={() => setSelected(r)}>
              <rect
                x={bx}
                y={by}
                width={bw}
                height={bh}
                rx="4"
                fill={barColor(val)}
                opacity={highlighted ? 1 : 0.78}
                stroke={highlighted ? "#0f4c5c" : "none"}
                strokeWidth={highlighted ? 2.5 : 0}
              />
            </g>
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
            ({Math.round(selected.q50)} air score · {plainAirBand(selected.q50).tip})
          </>
        ) : (
          lang === "hi"
            ? "किसी भी बार को टैप करें और देखें उस समय हवा कैसी होगी। छोटी बार = साफ़ हवा।"
            : "Tap or hover any bar to check air quality at that hour. Shorter bars = cleaner air."
        )}
      </div>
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
  hours,
  day,
  onOpenTech,
}) {
  const best = data?.best_slot;
  const vInfo = best ? friendlyVerdict(best.verdict, lang) : null;
  const trustInfo = best ? friendlyTrust(best.confidence_label, lang) : null;
  const airInfo = best ? plainAirBand(best.pm25.q50) : null;
  const isGlobal = Boolean(data?.is_global_fallback || data?.source === "cams_global");

  const plainReason = useMemo(() => {
    if (!best) return "";
    const diff = best.pm25.q50 <= 60
      ? "Air is expected to be clean enough for full outdoor practice."
      : best.pm25.q50 <= 120
        ? "This is the cleanest stretch of the day — lighter than the morning and night smog peak."
        : "Smog stays heavy across the whole window, so this is simply the least polluted option.";
    const trustNote = isGlobal
      ? " Shown using the global CAMS air forecast because this city is outside our trained Delhi-NCR area."
      : best.confidence_label === "Low"
        ? " Note: nearby air sensors haven't updated very recently or are farther away, so treat this estimate with extra care."
        : "";
    return diff + trustNote;
  }, [best, isGlobal]);

  // Identify best pick among nearby grounds (if summaries loaded)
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
      {best && vInfo && (
        <section className={`card hero ${vInfo.cls}`}>
          <div className="hero-top">
            <span className="verdict-pill">
              <span>{vInfo.emoji}</span> {vInfo.pill}
            </span>
            {trustInfo && <span className={`trust-pill ${trustInfo.cls}`}>{trustInfo.text}</span>}
          </div>
          <p className="hero-label">
            {lang === "hi" ? `${selectedGround.name} पर सबसे अच्छा समय` : `Best ${hours}-hour window at ${selectedGround.name}`}
          </p>
          <p className="hero-time">
            {fmtTimeIST(best.start)} – {fmtTimeIST(best.end)} IST
          </p>
          <div className="hero-day">
            {fmtShortDay(best.start)} · {selectedGround.area}
            {selectedGround.distanceKm !== undefined ? ` · ${selectedGround.distanceKm.toFixed(1)} km from you` : ""}
          </div>
          <p className="hero-air">
            {airInfo.label} (expected air score: {Math.round(best.pm25.q50)} · lower is cleaner)
          </p>
          <p className="hero-msg">{vInfo.msg}</p>
          <div className="hero-why">
            <strong>{lang === "hi" ? "यह समय क्यों?" : "Why this window?"}</strong> {plainReason}
          </div>
        </section>
      )}

      {!isGlobal && (
        <section className="card">
          <h2 className="section-title">
            {lang === "hi" ? "आपके पास के क्रिकेट मैदान" : "Cricket grounds nearest to you"}
          </h2>
          <p className="section-sub">
            {lang === "hi"
              ? "हर मैदान का अलग पूर्वानुमान देखने के लिए टैप करें।"
              : "Showing the closest real grounds to your chosen area. Tap any card for its unique forecast."}
          </p>
          <div className="grounds-grid" style={{ gridTemplateColumns: "repeat(2, 1fr)" }}>
            {nearbyGrounds.map((g) => {
              const sum = nearbySummaries[g.id];
              const gv = sum ? friendlyVerdict(sum.verdict, lang) : null;
              const isBest = g.id === bestPickId && Boolean(sum);
              return (
                <button
                  key={g.id}
                  className={`ground-chip ${g.id === selectedGround.id ? "selected" : ""}`}
                  onClick={() => onSelectGround(g)}
                >
                  {isBest && <span className="rec-badge">{lang === "hi" ? "सबसे साफ़" : "Cleanest nearby"}</span>}
                  <div className="g-id">
                    <span>{g.shortName}</span>
                    {gv && <span className={`mini-pill ${gv.cls}`}>{gv.pill.split(" ")[0]}</span>}
                  </div>
                  <div className="g-pm">
                    {sum ? plainAirBand(sum.q50).label : "Tap to check"}
                  </div>
                  <div className="g-sub">
                    {g.distanceKm.toFixed(1)} km away · {g.area}
                    {sum ? ` · ${Math.round(sum.q50)} score` : ""}
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {data.hourly?.length > 0 && (
        <section className="card">
          <h2 className="section-title">
            {lang === "hi" ? "अगले 48 घंटों की हवा (आसान चार्ट)" : "Next 48 Hours — Air Quality Outlook"}
          </h2>
          <p className="section-sub">
            {lang === "hi"
              ? `चुना गया दिन: ${day === "today" ? "आज" : "कल"} · छोटी हरी बार सबसे साफ़ है।`
              : `Forecast for ${selectedGround.shortName}. Shorter green bars mean cleaner air; taller red bars mean heavier smog.`}
          </p>
          <SimpleHourlyChart hourly={data.hourly} bestSlot={best} lang={lang} />
        </section>
      )}

      <section className="card">
        <h2 className="section-title">
          {lang === "hi" ? "रंगों का मतलब (आसान गाइड)" : "Quick Color Guide (Easy Legend)"}
        </h2>
        <div className="guide-list">
          <div className="guide-row go">
            <span className="guide-dot" />
            <div><strong>Green · Safe to Play (0–60)</strong> — Clean enough for full running & cricket practice.</div>
          </div>
          <div className="guide-row light">
            <span className="guide-dot" />
            <div><strong>Amber · Play Light (61–120)</strong> — Moderate haze. Keep drills shorter and take water breaks.</div>
          </div>
          <div className="guide-row avoid">
            <span className="guide-dot" />
            <div><strong>Red · Skip Outdoor (120+)</strong> — Heavy smog. Better to train indoors or reschedule.</div>
          </div>
        </div>
      </section>

      <div className="tech-cta">
        <span>
          {lang === "hi"
            ? "मॉडल के आँकड़े, सेंसर वज़न और सटीकता देखना चाहते हैं?"
            : "Judge, coach, or engineer? See uncertainty bands, sensor weights & model proof."}
        </span>
        <button onClick={onOpenTech}>
          {lang === "hi" ? "तकनीकी डैशबोर्ड →" : "Open Tech Details →"}
        </button>
      </div>
    </>
  );
}
