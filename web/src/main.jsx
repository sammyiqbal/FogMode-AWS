import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import {
  NCR_LOCATIONS,
  recommendGroundForLocation,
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
  const [ground, setGround] = useState(() => localStorage.getItem("caw_ground") || "A");
  const [manualGround, setManualGround] = useState(false);
  const [hours, setHours] = useState(() => Number(localStorage.getItem("caw_hours") || 2));
  const [day, setDay] = useState(() => localStorage.getItem("caw_day") || "today");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => { localStorage.setItem("caw_view", view); }, [view]);
  useEffect(() => { localStorage.setItem("caw_lang", lang); }, [lang]);
  useEffect(() => { localStorage.setItem("caw_loc", locId); }, [locId]);
  useEffect(() => { localStorage.setItem("caw_ground", ground); }, [ground]);
  useEffect(() => { localStorage.setItem("caw_hours", String(hours)); }, [hours]);
  useEffect(() => { localStorage.setItem("caw_day", day); }, [day]);

  const activeLocation = useMemo(() => {
    if (locId === "gps" && customCoords) {
      return { id: "gps", label: "Your GPS location", lat: customCoords.lat, lon: customCoords.lon, outsideCore: false };
    }
    return NCR_LOCATIONS.find((l) => l.id === locId) || NCR_LOCATIONS[0];
  }, [locId, customCoords]);

  const load = async (g = ground) => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_URL}/forecast?ground=${encodeURIComponent(g)}&hours=${hours}&day=${day}`);
      if (!res.ok) throw new Error(`API returned HTTP ${res.status}`);
      setData(await res.json());
    } catch (e) {
      setError(e.message || "Could not load forecast.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(ground); }, [ground, hours, day]);

  // Compute recommended ground whenever user's location or live other_grounds changes
  const recommendation = useMemo(
    () => recommendGroundForLocation(activeLocation.lat, activeLocation.lon, data?.other_grounds || []),
    [activeLocation, data?.other_grounds]
  );

  // When user actively changes location (not clicking a specific ground), auto-switch to recommended ground
  const handleLocationChange = (newLocId) => {
    setManualGround(false);
    setGpsStatus("");
    setLocId(newLocId);
    const chosen = NCR_LOCATIONS.find((l) => l.id === newLocId);
    if (chosen) {
      const rec = recommendGroundForLocation(chosen.lat, chosen.lon, data?.other_grounds || []);
      setGround(rec.recommendedId);
    }
  };

  const handleUseGps = () => {
    if (!navigator.geolocation) {
      setGpsStatus("GPS not supported in this browser.");
      return;
    }
    setGpsStatus("Locating...");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const coords = { lat: pos.coords.latitude, lon: pos.coords.longitude };
        setCustomCoords(coords);
        setLocId("gps");
        setManualGround(false);
        const rec = recommendGroundForLocation(coords.lat, coords.lon, data?.other_grounds || []);
        setGround(rec.recommendedId);
        setGpsStatus("Using your location");
      },
      () => setGpsStatus("Location access denied — pick an area from the list."),
      { timeout: 8000 }
    );
  };

  const handleSelectGround = (gid) => {
    setManualGround(true);
    setGround(gid);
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

      {/* 2-Dashboard Switcher */}
      <nav className="view-tabs" aria-label="Dashboard mode">
        <button className={view === "simple" ? "active" : ""} onClick={() => setView("simple")}>
          {lang === "hi" ? "आसान दृश्य (Simple)" : "Simple View"}
        </button>
        <button className={view === "tech" ? "active" : ""} onClick={() => setView("tech")}>
          {lang === "hi" ? "तकनीकी डेटा (Tech)" : "Tech Details"}
        </button>
      </nav>

      {/* Smart Location Picker + Practice Controls */}
      <section className="card controls">
        <div>
          <label htmlFor="location-select">
            {lang === "hi" ? "आप कहाँ से खेल रहे हैं? (इलाका चुनें)" : "Where are you playing? (Choose your area)"}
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

        <div className={`suggest-box ${activeLocation.outsideCore ? "warn" : ""}`}>
          {activeLocation.outsideCore ? (
            <>
              <strong>Heads up:</strong> {activeLocation.label} is outside our 6-station Delhi-NCR training zone. Showing the best nearby ground option —{" "}
              {recommendation.reason}
            </>
          ) : (
            <>
              <strong>{lang === "hi" ? "स्मार्ट सुझाव:" : "Suggested ground:"}</strong> {recommendation.reason}
              {manualGround && recommendation.recommendedId !== ground && " (You switched manually.)"}
            </>
          )}
        </div>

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
            ? "रीडिंग 6 घंटे से पुरानी है — CAMS मॉडल पूर्वानुमान दिखाया जा रहा है।"
            : "Sensor readings are over 6 hours old — showing labelled CAMS model fallback."}
        </div>
      )}
      {error && (
        <div className="banner error">
          <span>{error}</span>
          <button onClick={() => load(ground)}>{lang === "hi" ? "पुनः प्रयास" : "Retry"}</button>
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
          ground={ground}
          setGround={handleSelectGround}
          hours={hours}
          day={day}
          recommendation={recommendation}
          onOpenTech={() => {
            setView("tech");
            window.scrollTo({ top: 0, behavior: "smooth" });
          }}
        />
      ) : (
        <TechDashboard data={data} ground={ground} setGround={handleSelectGround} />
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
