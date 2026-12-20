import React, { useMemo, useState } from "react";
import { ABLATION_ROWS } from "./locations";

// Verified full test-set metrics (Oct–Dec 2026 held-out winter, 24h horizon)
const FULL_CLF_METRICS = [
  { model: "Persistence", mae: 45.65, rmse: 67.28, r2: 0.435, mape: "46.8%", skill: "+0.000", prec: 0.790, rec: 0.763, f1: 0.777, auc: 0.865, cov: "—", pb: "—" },
  { model: "Same hour yesterday", mae: 45.65, rmse: 67.28, r2: 0.435, mape: "46.8%", skill: "+0.000", prec: 0.790, rec: 0.763, f1: 0.777, auc: 0.865, cov: "—", pb: "—" },
  { model: "CAMS global forecast", mae: 57.05, rmse: 84.81, r2: 0.100, mape: "44.4%", skill: "−0.250", prec: 0.759, rec: 0.451, f1: 0.566, auc: 0.798, cov: "—", pb: "—" },
  { model: "Ridge Regression", mae: 45.97, rmse: 63.99, r2: 0.488, mape: "50.5%", skill: "−0.007", prec: 0.710, rec: 0.862, f1: 0.779, auc: 0.870, cov: "—", pb: "—" },
  { model: "LightGBM v1.0.0 (raw)", mae: 45.58, rmse: 62.84, r2: 0.506, mape: "48.1%", skill: "+0.001", prec: 0.727, rec: 0.840, f1: 0.780, auc: 0.873, cov: "61.5%", pb: "14.78" },
  { model: "LightGBM v1.2.0 (log1p)", mae: 45.13, rmse: 63.66, r2: 0.493, mape: "44.2%", skill: "+0.011", prec: 0.749, rec: 0.810, f1: 0.778, auc: 0.876, cov: "69.6%", pb: "14.33" },
  { model: "LightGBM v1.3.0 (ensemble, active)", mae: 37.45, rmse: 54.78, r2: 0.625, mape: "35.3%", skill: "+0.180", prec: 0.817, rec: 0.787, f1: 0.802, auc: 0.908, cov: "75.1%", pb: "11.99" },
];

const V13_HORIZONS = [
  { h: "6h", n: "9,938", mae: 35.47, rmse: 52.09, r2: 0.660, skill: "+0.368", f1: 0.824, auc: 0.921, within1: "91.8%", cov: "77.0%", pb: "11.35" },
  { h: "12h", n: "9,908", mae: 36.54, rmse: 53.46, r2: 0.642, skill: "+0.474", f1: 0.812, auc: 0.914, within1: "91.2%", cov: "76.2%", pb: "11.68" },
  { h: "24h", n: "9,853", mae: 37.45, rmse: 54.78, r2: 0.625, skill: "+0.180", f1: 0.802, auc: 0.908, within1: "90.4%", cov: "75.1%", pb: "11.99" },
  { h: "48h", n: "9,785", mae: 42.06, rmse: 60.55, r2: 0.543, skill: "+0.253", f1: 0.772, auc: 0.881, within1: "86.8%", cov: "71.0%", pb: "13.55" },
];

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
  const w = 620;
  const h = 235;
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
  const bandLower = [...hourly].reverse().map((r, idx) => `L${x(hourly.length - 1 - idx).toFixed(1)},${y(r.q10).toFixed(1)}`).join(" ");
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
        <span><i className="swatch" style={{ background: "rgba(15,76,92,0.28)" }} /> q10–q90 uncertainty band</span>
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
            x={x(bestStartIdx)} y={padT}
            width={Math.max(14, (bestEndIdx >= 0 ? x(bestEndIdx) : x(Math.min(hourly.length - 1, bestStartIdx + 2))) - x(bestStartIdx))}
            height={innerH} fill="#0f4c5c" opacity="0.18" stroke="#0f4c5c" strokeDasharray="3,2" strokeWidth="1"
          />
        )}
        {bandPath && <path d={bandPath} fill="#0f4c5c" opacity="0.22" />}
        {medianPath && <path d={medianPath} fill="none" stroke="#0f4c5c" strokeWidth="2.4" strokeLinejoin="round" />}
        {[0, 60, 120, 250, maxY].filter((v, i, a) => v <= maxY && a.indexOf(v) === i).map((tick) => (
          <g key={tick}>
            <line x1={padL} y1={y(tick)} x2={w - padR} y2={y(tick)} stroke="#94a3b8" strokeDasharray="3,3" strokeWidth="0.7" />
            <text x={padL - 6} y={y(tick) + 4} textAnchor="end" fontSize="10" fill="#334155">{tick}</text>
          </g>
        ))}
        {hourly.map((r, i) => (
          <circle
            key={r.ts} cx={x(i)} cy={y(r.q50)} r={selected?.ts === r.ts ? 5 : 9}
            fill={selected?.ts === r.ts ? "#0f4c5c" : "transparent"} style={{ cursor: "pointer" }}
            onMouseEnter={() => setSelected(r)} onClick={() => setSelected(r)}
          />
        ))}
        {[0, Math.floor(hourly.length / 2), hourly.length - 1]
          .filter((v, i, a) => v >= 0 && v < hourly.length && a.indexOf(v) === i)
          .map((i) => (
            <text key={i} x={x(i)} y={h - 8} textAnchor={i === 0 ? "start" : i === hourly.length - 1 ? "end" : "middle"} fontSize="10" fill="#334155">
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
  const isGlobal = Boolean(data?.is_global_fallback || data?.source === "cams_global");

  return (
    <>
      <section className="card" style={{ marginBottom: 14 }}>
        <h2 className="section-title">
          {isGlobal ? "Global Fallback Telemetry" : "Dynamic Fusion Telemetry"} — {selectedGround.name}
        </h2>
        <p className="section-sub">
          Coords: <code>{selectedGround.lat.toFixed(4)}, {selectedGround.lon.toFixed(4)}</code> · Issued UTC:{" "}
          <code>{data.issued_at}</code> · Source: <code>{data.source}</code>
          {data.trained_on ? <> · Trained: <code>{data.trained_on}</code></> : null}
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
            <div className="k-val">{best ? `${Number(best.confidence).toFixed(3)} (${best.confidence_label})` : "—"}</div>
          </div>
          <div className="kpi">
            <div className="k-label">q10 / q50 / q90 (µg/m³)</div>
            <div className="k-val">{best ? `${best.pm25.q10} / ${best.pm25.q50} / ${best.pm25.q90}` : "—"}</div>
          </div>
        </div>
        {best?.reason && (
          <p style={{ fontSize: "0.84rem", color: "#334155", marginBottom: 0, marginTop: 10 }}>
            <strong>Decision rationale:</strong> {best.reason}{" "}
            <em>(S = q50 + 0.5 × (q90 − q50); Go iff avg q50 ≤ 60 and max q90 ≤ 90 µg/m³)</em>
          </p>
        )}
      </section>

      <div className="dash-grid cols-wide-left">
        {data.hourly?.length > 0 && (
          <section className="card">
            <h2 className="section-title">48-Hour Quantile Forecast Band (PM2.5, µg/m³)</h2>
            <p className="section-sub">
              {isGlobal
                ? "CAMS global forecast (~45 km grid). Band is an illustrative ±20% guide around CAMS point value."
                : <>LightGBM <code>v1.3.0</code> 3-family ensemble (Direct <code>log1p</code> + Residual <code>log1p</code> + Direct raw, 94 causal features, non-crossing sorted) fused across nearest 2 of S1–S6.</>}
            </p>
            <QuantileRangeChart hourly={data.hourly} bestSlot={best} />
          </section>
        )}

        <section className="card">
          <h2 className="section-title">Nearest Stations — Fusion Weights</h2>
          <p className="section-sub">
            <code>wᵢ(t) = exp(−ageᵢ / 3h) × exp(−distᵢ / 10 km)</code>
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
          {otherSlots.length > 0 && (
            <div style={{ marginTop: 14, paddingTop: 10, borderTop: "1px solid #e2e8f0" }}>
              <h3 className="section-title" style={{ fontSize: "0.9rem" }}>Alternative Ranked Slots (#2 &amp; #3)</h3>
              {otherSlots.map((s) => (
                <div className="alt-slot" key={s.start}>
                  <div>
                    <strong>{fmtDateIST(s.start)}, {fmtTimeIST(s.start)} – {fmtTimeIST(s.end)}</strong>
                    <div style={{ fontSize: "0.76rem", color: "#64748b" }}>
                      S={s.score} · q50={s.pm25.q50} · peak q90={s.peak_q90}
                    </div>
                  </div>
                  <span className={`mini-pill ${verdictClass(s.verdict)}`}>{s.verdict}</span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {!isGlobal && nearbyGrounds.length > 0 && (
        <section className="card" style={{ marginBottom: 14 }}>
          <h2 className="section-title">Nearby Grounds — Quantile Comparison</h2>
          <div className="table-wrap">
            <table className="proof-table">
              <thead>
                <tr><th>Ground</th><th>Dist</th><th>Verdict</th><th>q10</th><th>q50</th><th>q90</th><th>Conf</th></tr>
              </thead>
              <tbody>
                {nearbyGrounds.map((g) => {
                  const s = nearbySummaries[g.id];
                  return (
                    <tr key={g.id} className={g.id === selectedGround.id ? "highlight" : ""} style={{ cursor: "pointer" }} onClick={() => onSelectGround(g)}>
                      <td>{g.name}</td>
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

      <div style={{ display: "grid", gap: 14 }}>
        <section className="card">
          <h2 className="section-title">Full Evaluation Metrics @ 24h (Oct–Dec 2026 Test)</h2>
          <p className="section-sub">
            High-smog alert threshold: <strong>PM2.5 &gt; 120 µg/m³</strong> · Active: <code>v1.3.0</code> (94 features, 20m pre-test) ·{" "}
            <a href="https://github.com/sammyiqbal/FogMode-AWS/blob/main/reports/full_metrics.md" target="_blank" rel="noreferrer" style={{ color: "#0f4c5c", fontWeight: 600 }}>
              Full report on GitHub ↗
            </a>
          </p>
          <div className="table-wrap">
            <table className="proof-table">
              <thead>
                <tr><th>Model</th><th>MAE</th><th>RMSE</th><th>R²</th><th>MAPE</th><th>Skill</th><th>Prec</th><th>Rec</th><th>F1</th><th>AUC</th><th>Cov80</th><th>Pinball</th></tr>
              </thead>
              <tbody>
                {FULL_CLF_METRICS.map((r) => (
                  <tr key={r.model} className={r.model.includes("active") ? "highlight" : ""}>
                    <td>{r.model}</td>
                    <td>{r.mae.toFixed(2)}</td>
                    <td>{r.rmse.toFixed(2)}</td>
                    <td>{r.r2.toFixed(3)}</td>
                    <td>{r.mape}</td>
                    <td>{r.skill}</td>
                    <td>{r.prec.toFixed(3)}</td>
                    <td>{r.rec.toFixed(3)}</td>
                    <td>{r.f1.toFixed(3)}</td>
                    <td>{r.auc.toFixed(3)}</td>
                    <td>{r.cov}</td>
                    <td>{r.pb}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p style={{ fontSize: "0.76rem", color: "#64748b", marginBottom: 0, marginTop: 8 }}>
            *Safety check @ 24h: only <strong>1.05%</strong> (47 / 4,460) of actual Avoid (&gt;120) hours misclassified as Go (≤60). Verdict Macro-F1 = <strong>0.673</strong>.
          </p>
        </section>

        <section className="card">
          <h2 className="section-title">Active Model (<code>v1.3.0</code>) Across Forecast Horizons</h2>
          <p className="section-sub">Locked held-out winter test (Oct–Dec 2026). Beats Persistence at every horizon (up to <strong>−47.4% MAE</strong> at 12h).</p>
          <div className="table-wrap">
            <table className="proof-table">
              <thead>
                <tr><th>Horizon</th><th>N</th><th>MAE</th><th>RMSE</th><th>R²</th><th>Skill</th><th>F1 (&gt;120)</th><th>AUC</th><th>±1 Band</th><th>Cov80</th><th>Pinball</th></tr>
              </thead>
              <tbody>
                {V13_HORIZONS.map((r) => (
                  <tr key={r.h} className={r.h === "24h" ? "highlight" : ""}>
                    <td>{r.h}</td>
                    <td>{r.n}</td>
                    <td>{r.mae.toFixed(2)}</td>
                    <td>{r.rmse.toFixed(2)}</td>
                    <td>{r.r2.toFixed(3)}</td>
                    <td>{r.skill}</td>
                    <td>{r.f1.toFixed(3)}</td>
                    <td>{r.auc.toFixed(3)}</td>
                    <td>{r.within1}</td>
                    <td>{r.cov}</td>
                    <td>{r.pb}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="card">
          <h2 className="section-title">Feature-Group Ablation Study (v1.0.0 Baseline @ 24h)</h2>
          <p className="section-sub">Positive Δ MAE means removing that feature group hurt accuracy. Dropping raw temp/dew-point/pressure motivated <code>v1.3.0</code>.</p>
          <div className="table-wrap">
            <table className="proof-table">
              <thead>
                <tr><th>Variant</th><th># Feat</th><th>MAE @24h</th><th>Δ vs Full</th><th>Cov80</th></tr>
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
          <p style={{ fontSize: "0.76rem", color: "#64748b", marginBottom: 0 }}>
            *Absolute weather slightly overfit warming Feb–Mar val vs Oct–Dec winter test.
          </p>
        </section>
      </div>
    </>
  );
}
