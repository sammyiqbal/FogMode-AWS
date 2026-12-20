import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import {
  NCR_LOCATIONS,
  PRACTICE_GROUNDS,
  findNearbyGrounds,
} from "./locations";
import SimpleDashboard from "./SimpleDashboard";
import TechDashboard from "./TechDashboard";

const API_URL = (
  import.meta.env.VITE_API_URL || "https://313bj7zjoc.execute-api.ap-south-1.amazonaws.com"
).replace(/\/$/, "");

function App() {
  const [view, setView] = useState(() => localStorage.getItem("caw_view") || "simple");
  const [lang, setLang] = useState(() => localStorage.getItem("caw_lang") || "en");
  const [locId, setLocId] = useState(() => localStorage.getItem("caw_loc") || "sonipat");
  const [customCoords, setCustomCoords] = useState(null);
  const [gpsStatus, setGpsStatus] = useState("");
  const [selectedGroundId, setSelectedGroundId] = useState(() => localStorage.getItem("caw_gid") || "sonipat_campus");
  const [hours, setHours] = useState(() => Number(localStorage.getItem("caw_hours") || 2));
  const [day, setDay] = useState(() => localStorage.getItem("caw_day") || "today");
  const [data, setData] = useState(null);
  const [nearbySummaries, setNearbySummaries] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => { localStorage.setItem("caw_view", view); }, [view]);
  useEffect(() => { localStorage.setItem("caw_lang", lang); }, [lang]);
  useEffect(() => { localStorage.setItem("caw_loc", locId); }, [locId]);
  useEffect(() => { localStorage.setItem("caw_gid", selectedGroundId); }, [selectedGroundId]);
  useEffect(() => { localStorage.setItem("caw_hours", String(hours)); }, [hours]);
  useEffect(() => { localStorage.setItem("caw_day", day); }, [day]);

  const activeLocation = useMemo(() => {
    if (locId === "gps" && customCoords) {
      return { id: "gps", label: "Your GPS location", lat: customCoords.lat, lon: customCoords.lon, outsideCore: false };
    }
    return NCR_LOCATIONS.find((l) => l.id === locId) || NCR_LOCATIONS[0];
  }, [locId, customCoords]);

  // Nearest 4 real cricket grounds to the user's chosen location / GPS pin
  const nearbyGrounds = useMemo(
    () => findNearbyGrounds(activeLocation.lat, activeLocation.lon, 4),
    [activeLocation]
  );

  const selectedGround = useMemo(() => {
    const inNearby = nearbyGrounds.find((g) => g.id === selectedGroundId);
    if (inNearby) return inNearby;
    const any = PRACTICE_GROUNDS.find((g) => g.id === selectedGroundId);
    if (any) return { ...any, distanceKm: nearbyGrounds[0]?.distanceKm };
    return nearbyGrounds[0];
  }, [nearbyGrounds, selectedGroundId]);

  // Fetch main dynamic forecast for the selected ground's exact (lat, lon)
  const loadSelected = async (g = selectedGround) => {
    if (!g) return;
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({
        lat: String(g.lat),
        lon: String(g.lon),
        name: g.name,
        hours: String(hours),
        day,
      });
      const res = await fetch(`${API_URL}/forecast?${qs.toString()}`);
      if (!res.ok) throw new Error(`API returned HTTP ${res.status}`);
      const json = await res.json();
      setData(json);
      if (json.best_slot) {
        setNearbySummaries((prev) => ({
          ...prev,
          [g.id]: {
            verdict: json.best_slot.verdict,
            q10: json.best_slot.pm25.q10,
            q50: json.best_slot.pm25.q50,
            q90: json.best_slot.pm25.q90,
            confidence: json.best_slot.confidence,
          },
        }));
      }
    } catch (e) {
      setError(e.message || "Could not load forecast.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSelected(selectedGround);
  }, [selectedGround.id, hours, day]);

  // Load summary verdicts for all 4 nearby grounds in parallel so user can compare cleanly
  useEffect(() => {
    let cancelled = false;
    const fetchAll = async () => {
      const updates = {};
      await Promise.all(
        nearbyGrounds.map(async (g) => {
          try {
            const qs = new URLSearchParams({
              lat: String(g.lat),
              lon: String(g.lon),
              name: g.name,
              hours: String(hours),
              day,
            });
            const r = await fetch(`${API_URL}/forecast?${qs.toString()}`);
            if (!r.ok) return;
            const j = await r.json();
            if (j.best_slot) {
              updates[g.id] = {
                verdict: j.best_slot.verdict,
                q10: j.best_slot.pm25.q10,
                q50: j.best_slot.pm25.q50,
                q90: j.best_slot.pm25.q90,
                confidence: j.best_slot.confidence,
              };
            }
          } catch {
            // keep individual card gracefully unloaded on transient error
          }
        })
      );
      if (!cancelled && Object.keys(updates).length) {
        setNearbySummaries((prev) => ({ ...prev, ...updates }));
      }
    };
    fetchAll();
    return () => { cancelled = true; };
  }, [nearbyGrounds.map((g) => g.id).join(","), hours, day]);

  const handleLocationChange = (newLocId) => {
    setGpsStatus("");
    setLocId(newLocId);
    const chosen = NCR_LOCATIONS.find((l) => l.id === newLocId);
    if (chosen) {
      const nearest = findNearbyGrounds(chosen.lat, chosen.lon, 1)[0];
      if (nearest) setSelectedGroundId(nearest.id);
    }
  };

  const handleUseGps = () => {
    if (!navigator.geolocation) {
      setGpsStatus("GPS not supported in this browser.");
      return;
    }
    setGpsStatus("Finding nearest cricket grounds...");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const coords = { lat: pos.coords.latitude, lon: pos.coords.longitude };
        setCustomCoords(coords);
        setLocId("gps");
        const nearest = findNearbyGrounds(coords.lat, coords.lon, 1)[0];
        if (nearest) setSelectedGroundId(nearest.id);
        setGpsStatus("Showing grounds nearest to your GPS location");
      },
      () => setGpsStatus("Location access denied — pick an area from the list."),
      { timeout: 8000 }
    );
  };

  const ageMin = data?.issued_at
    ? Math.max(0, Math.round((Date.now() - new Date(data.issued_at).getTime()) / 60000))
    : null;
  const isStale = Boolean(data?.source === "cams_fallback" || data?.stale);

  return (
    <main className="app">
      <header className="header">
        <div className="brand-row">
          <div className="logo-dot">AQ</div>
          <div>
            <h1>{lang === "hi" ? "क्लियर एयर विंडो" : "Clear Air Window"}</h1>
            <p className="updated">
              {ageMin !== null
                ? lang === "hi"
                  ? `${ageMin < 60 ? `${ageMin} मिनट` : `${(ageMin / 60).toFixed(1)} घंटे`} पहले अपडेट · IST`
                  : `Updated ${ageMin < 60 ? `${ageMin} min` : `${(ageMin / 60).toFixed(1)} h`} ago · IST`
                : lang === "hi"
                  ? "क्रिकेट प्रैक्टिस के लिए हवा का पूर्वानुमान"
                  : "Cricket practice air quality planner"}
            </p>
          </div>
        </div>
        <button className="lang-btn" onClick={() => setLang(lang === "en" ? "hi" : "en")}>
          {lang === "en" ? "हिन्दी" : "EN"}
        </button>
      </header>

      <nav className="view-tabs" aria-label="Dashboard mode">
        <button className={view === "simple" ? "active" : ""} onClick={() => setView("simple")}>
          {lang === "hi" ? "आसान दृश्य (Simple)" : "Simple View"}
        </button>
        <button className={view === "tech" ? "active" : ""} onClick={() => setView("tech")}>
          {lang === "hi" ? "तकनीकी डेटा (Tech)" : "Tech Details"}
        </button>
      </nav>

      <section className="card controls">
        <div>
          <label htmlFor="location-select">
            {lang === "hi" ? "1. आपका इलाका चुनें (पास के मैदान मिलेंगे)" : "1. Where are you? (Finds nearest cricket grounds)"}
          </label>
          <div className="loc-row">
            <select id="location-select" value={locId} onChange={(e) => handleLocationChange(e.target.value)}>
              {customCoords && <option value="gps">My GPS Location</option>}
              {NCR_LOCATIONS.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.label} — {l.group}
                </option>
              ))}
            </select>
            <button type="button" className="gps-btn" onClick={handleUseGps}>
              {lang === "hi" ? "मेरी लोकेशन" : "Use GPS"}
            </button>
          </div>
          {gpsStatus && <div style={{ fontSize: "0.76rem", color: "#475569", marginTop: 4 }}>{gpsStatus}</div>}
        </div>

        <div>
          <label htmlFor="ground-select">
            {lang === "hi" ? "2. मैदान चुनें (14 दिल्ली-NCR मैदान)" : "2. Pick a cricket ground (14 Delhi-NCR venues)"}
          </label>
          <select id="ground-select" value={selectedGround.id} onChange={(e) => setSelectedGroundId(e.target.value)}>
            <optgroup label={`Nearest to ${activeLocation.label}`}>
              {nearbyGrounds.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name} ({g.distanceKm.toFixed(1)} km away)
                </option>
              ))}
            </optgroup>
            <optgroup label="All other Delhi-NCR grounds">
              {PRACTICE_GROUNDS.filter((g) => !nearbyGrounds.some((n) => n.id === g.id)).map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name} — {g.area}
                </option>
              ))}
            </optgroup>
          </select>
        </div>

        {(activeLocation.outsideCore || selectedGround.outsideCore) && (
          <div className="suggest-box warn">
            <strong>Heads up:</strong> This venue is outside our 6-station core training zone (Sonipat–North/Central Delhi). Forecast fuses the 2 closest sensors — check the lower trust badge.
          </div>
        )}

        <div className="row-2">
          <div>
            <label>{lang === "hi" ? "कितनी देर खेलना है?" : "How long is practice?"}</label>
            <div className="seg">
              {[1, 2, 3].map((d) => (
                <button key={d} className={hours === d ? "active" : ""} onClick={() => setHours(d)}>
                  {d}h
                </button>
              ))}
            </div>
          </div>
          <div>
            <label>{lang === "hi" ? "किस दिन?" : "Which day?"}</label>
            <div className="seg">
              <button className={day === "today" ? "active" : ""} onClick={() => setDay("today")}>
                {lang === "hi" ? "आज" : "Today"}
              </button>
              <button className={day === "tomorrow" ? "active" : ""} onClick={() => setDay("tomorrow")}>
                {lang === "hi" ? "कल" : "Tomorrow"}
              </button>
            </div>
          </div>
        </div>
      </section>

      {isStale && (
        <div className="banner">
          {lang === "hi"
            ? "रीडिंग 6 घंटे से पुरानी है — सेंसर डेटा पुराना है, सावधानी से उपयोग करें।"
            : "Sensor readings are over 6 hours old — using the latest available model forecast with low trust."}
        </div>
      )}
      {error && (
        <div className="banner error">
          <span>{error}</span>
          <button onClick={() => loadSelected(selectedGround)}>{lang === "hi" ? "पुनः प्रयास" : "Retry"}</button>
        </div>
      )}

      {loading ? (
        <>
          <div className="skeleton" />
          <div className="skeleton" style={{ height: 220 }} />
        </>
      ) : !data || !(data.stations || []).length ? (
        <div className="card">No monitoring stations found for this ground.</div>
      ) : view === "simple" ? (
        <SimpleDashboard
          data={data}
          lang={lang}
          selectedGround={selectedGround}
          nearbyGrounds={nearbyGrounds}
          onSelectGround={(g) => setSelectedGroundId(g.id)}
          nearbySummaries={nearbySummaries}
          hours={hours}
          day={day}
          onOpenTech={() => {
            setView("tech");
            window.scrollTo({ top: 0, behavior: "smooth" });
          }}
        />
      ) : (
        <TechDashboard
          data={data}
          selectedGround={selectedGround}
          nearbyGrounds={nearbyGrounds}
          nearbySummaries={nearbySummaries}
          onSelectGround={(g) => setSelectedGroundId(g.id)}
        />
      )}

      <footer className="footer">
        <p>
          {lang === "hi"
            ? "ये सीमाएँ प्रैक्टिस योजना के लिए हैं, चिकित्सीय सलाह नहीं। CPCB बैंड 24 घंटे के औसत के लिए हैं; प्रति घंटा उपयोग एक अनुमान है।"
            : "These thresholds (Safe to Play / Play Light / Skip Outdoor) are design choices for a practice planner, not medical advice. CPCB bands are officially defined for 24-hour averages; hourly use is an approximation."}
        </p>
        <p>Data credits: OpenAQ and its providers · Open-Meteo (CC BY 4.0) · CAMS · NASA FIRMS</p>
        <p>
          <a href="https://github.com/sammyiqbal/FogMode-AWS" target="_blank" rel="noreferrer">
            GitHub Repository
          </a>{" "}
          · Powered by AWS (SageMaker-ready, Lambda, DynamoDB, S3, API Gateway, Amplify)
        </p>
      </footer>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
