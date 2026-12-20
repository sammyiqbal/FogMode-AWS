import React, { useMemo, useState } from "react";
import { ABLATION_ROWS } from "./locations";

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

function QuantileRangeChart({ hourly, bestSlot }) {
  const [selected, setSelected] = useState(null);
  const w = 600;
  const h = 225;
  const padL = 40;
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
        <span><i className="swatch" style={{ background: "rgba(15,76,92,0.28)" }} /> 10th–90th quantile band (q10–q90)</span>
        <span><i className="swatch" style={{ background: "#dcfce7", border: "1px solid #86efac" }} /> 0–60</span>
        <span><i className="swatch" style={{ background: "#fef9c3", border: "1px solid #fde047" }} /> 61–120</span>
        <span><i className="swatch" style={{ background: "#ffedd5", border: "1px solid #fdba74" }} /> 121–250</span>
        <span><i className="swatch" style={{ background: "#fee2e2", border: "1px solid #fca5a5" }} /> &gt;250</span>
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
        {[0, 60, 120, 250, maxY]
          .filter((v, i, a) => v <= maxY && a.indexOf(v) === i)
          .map((tick) => (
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
          ? `${fmtDateIST(selected.ts)}, ${fmtTimeIST(selected.ts)} IST · q10=${Number(selected.q10).toFixed(1)} | q50=${Number(selected.q50).toFixed(1)} | q90=${Number(selected.q90).toFixed(1)} µg/m³`
          : "Hover or tap any hour to inspect exact q10 / q50 / q90 quantile forecasts."}
      </div>
    </div>
  );
}

export default function TechDashboard({ data, selectedGround, nearbyGrounds, nearbySummaries, onSelectGround }) {
  const best = data?.best_slot;
  const stations = data?.stations || [];
  const otherSlots = data?.other_slots || [];
  const proof = data?.model_proof;
  const isGlobal = Boolean(data?.is_global_fallback || data?.source === "cams_global");

  return (
    <>
      <section className="card">
        <h2 className="section-title">
          {isGlobal ? "Global Fallback Telemetry" : "Dynamic Fusion Telemetry"} — {selectedGround.name}
        </h2>
        <p className="section-sub">
          Coords: <code>{selectedGround.lat.toFixed(4)}, {selectedGround.lon.toFixed(4)}</code> · Issued UTC:{" "}
          <code>{data.issued_at}</code> · Source: <code>{data.source}</code>
        </p>
        <div className="kpi-grid">
          <div className="kpi">
            <div className="k-label">Model Version</div>
            <div className="k-val">{data.model_version}</div>
          </div>
          <div className="kpi">
            <div className="k-label">Slot Score (S)</div>
            <div className="k-val">{best ? best.score : "—"}</div>
          </div>
          <div className="kpi">
            <div className="k-label">Confidence (Σw)</div>
            <div className="k-val">
              {best ? `${Number(best.confidence).toFixed(3)} (${best.confidence_label})` : "—"}
            </div>
          </div>
          <div className="kpi">
            <div className="k-label">q10 / q50 / q90</div>
            <div className="k-val">
              {best ? `${best.pm25.q10} / ${best.pm25.q50} / ${best.pm25.q90}` : "—"}
            </div>
          </div>
        </div>
        {best?.reason && (
          <p style={{ fontSize: "0.84rem", color: "#334155", marginBottom: 0, marginTop: 10 }}>
            <strong>Decision rationale:</strong> {best.reason}{" "}
            <em>(S = q50 + 0.5 × (q90 − q50); Go iff avg q50 ≤ 60 and max q90 ≤ 90 µg/m³)</em>
          </p>
        )}
      </section>

      {data.hourly?.length > 0 && (
        <section className="card">
          <h2 className="section-title">48-Hour Quantile Forecast Band (PM2.5, µg/m³)</h2>
          <p className="section-sub">
            {isGlobal
              ? "CAMS global forecast (~45 km grid, Open-Meteo). Shaded band is an illustrative ±20% guide around the CAMS point value — local LightGBM (2026-12-20) runs within 45 km of Delhi-NCR stations S1–S6."
              : <>LightGBM quantile models (<code>alpha ∈ &#123;0.1, 0.5, 0.9&#125;</code>, <code>log1p</code> target transform, non-crossing sorted) dynamically fused from the nearest 2 of 6 OpenAQ stations (S1–S6).</>}
          </p>
          <QuantileRangeChart hourly={data.hourly} bestSlot={best} />
        </section>
      )}

      {!isGlobal && nearbyGrounds.length > 0 && (
        <section className="card">
          <h2 className="section-title">Nearby Grounds — Quantile Comparison</h2>
          <div className="table-wrap">
            <table className="proof-table">
              <thead>
                <tr>
                  <th>Ground</th>
                  <th>Dist</th>
                  <th>Verdict</th>
                  <th>q10</th>
                  <th>q50</th>
                  <th>q90</th>
                  <th>Conf</th>
                </tr>
              </thead>
              <tbody>
                {nearbyGrounds.map((g) => {
                  const s = nearbySummaries[g.id];
                  return (
                    <tr
                      key={g.id}
                      className={g.id === selectedGround.id ? "highlight" : ""}
                      style={{ cursor: "pointer" }}
                      onClick={() => onSelectGround(g)}
                    >
                      <td>{g.shortName}</td>
                      <td>{g.distanceKm.toFixed(1)} km</td>
                      <td>{s ? <span className={`mini-pill ${verdictClass(s.verdict)}`}>{s.verdict}</span> : "…"}</td>
                      <td>{s ? Number(s.q10).toFixed(1) : "—"}</td>
                      <td>{s ? Number(s.q50).toFixed(1) : "—"}</td>
                      <td>{s ? Number(s.q90).toFixed(1) : "—"}</td>
                      <td>{s ? Number(s.confidence).toFixed(3) : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="card">
        <h2 className="section-title">Nearest 2 Stations — Freshness & Distance Fusion Weights</h2>
        <p className="section-sub">
          <code>wᵢ(t) = exp(-ageᵢ / 3h) × exp(-distᵢ / 10 km)</code> · Selected dynamically from S1–S6.
        </p>
        {stations.map((s) => (
          <div className={`station-row ${s.stale ? "stale" : ""}`} key={s.station_id}>
            <div>
              <strong>{s.name || s.station_id}</strong>
              <div style={{ fontSize: "0.78rem", color: "#64748b" }}>
                id={s.station_id} · dist={Number(s.distance_km).toFixed(2)} km · age=
                {s.age_minutes !== null && s.age_minutes !== undefined ? `${s.age_minutes} min` : "n/a"}
                {s.stale ? " · STALE (>6h)" : ""}
              </div>
            </div>
            <div className="wt-col">
              <strong>w={Number(s.weight).toFixed(3)}</strong>
              <div className="wt-bar">
                <div className="wt-fill" style={{ width: `${Math.min(100, Math.round(Number(s.weight) * 100))}%` }} />
              </div>
            </div>
          </div>
        ))}
      </section>

      {otherSlots.length > 0 && (
        <section className="card">
          <h2 className="section-title">Alternative Ranked Slots (#2 &amp; #3)</h2>
          {otherSlots.map((s) => (
            <div className="alt-slot" key={s.start}>
              <div>
                <strong>{fmtDateIST(s.start)}, {fmtTimeIST(s.start)} – {fmtTimeIST(s.end)} IST</strong>
                <div style={{ fontSize: "0.78rem", color: "#64748b" }}>
                  S={s.score} · q10={s.pm25.q10} / q50={s.pm25.q50} / q90={s.pm25.q90} · peak q90={s.peak_q90}
                </div>
              </div>
              <span className={`mini-pill ${verdictClass(s.verdict)}`}>{s.verdict}</span>
            </div>
          ))}
        </section>
      )}

      {proof?.rows && (
        <section className="card">
          <h2 className="section-title">Held-Out Test Results (Oct–Dec 2026 Winter)</h2>
          <p className="section-sub">{data.baseline_note} Split: 654k train / 118k val / 158k test stacked rows (zero leakage).</p>
          <div className="table-wrap">
            <table className="proof-table">
              <thead>
                <tr>
                  <th>Model</th>
                  <th>6h MAE</th>
                  <th>12h MAE</th>
                  <th>24h MAE</th>
                  <th>48h MAE</th>
                  <th>Recall&gt;120</th>
                  <th>Cov80</th>
                </tr>
              </thead>
              <tbody>
                {proof.rows.map((r) => (
                  <tr key={r.model} className={r.model.includes("active") ? "highlight" : ""}>
                    <td>{r.model}</td>
                    <td>{r.h6.toFixed(2)}</td>
                    <td>{r.h12.toFixed(2)}</td>
                    <td>{r.h24.toFixed(2)}</td>
                    <td>{r.h48.toFixed(2)}</td>
                    <td>{r.recall24.toFixed(3)}</td>
                    <td>{r.cov24 ? `${r.cov24.toFixed(1)}%` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="card">
        <h2 className="section-title">Feature-Group Ablation Study (@ 24h Horizon)</h2>
        <p className="section-sub">Positive Δ MAE means removing that feature group hurt accuracy.</p>
        <div className="table-wrap">
          <table className="proof-table">
            <thead>
              <tr>
                <th>Variant</th>
                <th># Feat</th>
                <th>MAE @24h</th>
                <th>Δ vs Full</th>
                <th>Cov80</th>
              </tr>
            </thead>
            <tbody>
              {ABLATION_ROWS.map((r) => (
                <tr key={r.variant} className={r.delta24 === 0 ? "highlight" : ""}>
                  <td>{r.variant}</td>
                  <td>{r.features}</td>
                  <td>{r.mae24.toFixed(2)}</td>
                  <td>{r.delta24 === 0 ? "—" : `${r.delta24 > 0 ? "+" : ""}${r.delta24.toFixed(2)}`}</td>
                  <td>{r.cov24.toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p style={{ fontSize: "0.78rem", color: "#64748b", marginBottom: 0 }}>
          *Absolute weather features slightly overfit the warming Feb–Mar 2026 validation split relative to the Oct–Dec 2026 winter test split.
        </p>
      </section>
    </>
  );
}
