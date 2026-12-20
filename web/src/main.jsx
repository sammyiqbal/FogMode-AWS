import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import {
  INDIA_CITIES,
  NCR_LOCATIONS,
  PRACTICE_GROUNDS,
  findNearbyGrounds,
} from "./locations";
import SimpleDashboard, { HeroVerdictCard } from "./SimpleDashboard";
import TechDashboard from "./TechDashboard";

const API_URL = (
  import.meta.env.VITE_API_URL || "https://313bj7zjoc.execute-api.ap-south-1.amazonaws.com"
).replace(/\/$/, "");

function App() {
  const [view, setView] = useState(() => localStorage.getItem("caw_view") || "simple");
  const [lang, setLang] = useState(() => localStorage.getItem("caw_lang") || "en");
  const [locId, setLocId] = useState(() => localStorage.getItem("caw_loc") || "sonipat");
  const [customPlace, setCustomPlace] = useState(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");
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
  useEffect(() => {
    if (locId !== "custom" && locId !== "gps") localStorage.setItem("caw_loc", locId);
  }, [locId]);
  useEffect(() => { localStorage.setItem("caw_gid", selectedGroundId); }, [selectedGroundId]);
  useEffect(() => { localStorage.setItem("caw_hours", String(hours)); }, [hours]);
  useEffect(() => { localStorage.setItem("caw_day", day); }, [day]);

  const activeLocation = useMemo(() => {
    if ((locId === "custom" || locId === "gps") && customPlace) return customPlace;
    return (
      NCR_LOCATIONS.find((l) => l.id === locId) ||
      INDIA_CITIES.find((c) => c.id === locId) ||
      NCR_LOCATIONS[0]
    );
  }, [locId, customPlace]);

  const isGlobalCity = Boolean(activeLocation.isGlobal);

  const nearbyGrounds = useMemo(
    () => (isGlobalCity ? [] : findNearbyGrounds(activeLocation.lat, activeLocation.lon, 4)),
    [activeLocation, isGlobalCity]
  );

  const selectedGround = useMemo(() => {
    if (isGlobalCity) {
      return {
        id: activeLocation.id,
        name: activeLocation.label,
        shortName: activeLocation.label,
        area: activeLocation.group || "India (Global CAMS)",
        lat: activeLocation.lat,
        lon: activeLocation.lon,
        isGlobal: true,
      };
    }
    const inNearby = nearbyGrounds.find((g) => g.id === selectedGroundId);
    if (inNearby) return inNearby;
    const any = PRACTICE_GROUNDS.find((g) => g.id === selectedGroundId);
    if (any) return { ...any, distanceKm: nearbyGrounds[0]?.distanceKm };
    return nearbyGrounds[0];
  }, [isGlobalCity, activeLocation, nearbyGrounds, selectedGroundId]);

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
      if (!g.isGlobal && json.best_slot) {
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
  }, [selectedGround.id, selectedGround.lat, selectedGround.lon, hours, day]);

  useEffect(() => {
    if (isGlobalCity || !nearbyGrounds.length) return;
    let cancelled = false;
    (async () => {
      const updates = {};
      await Promise.all(
        nearbyGrounds.map(async (g) => {
          try {
            const qs = new URLSearchParams({
              lat: String(g.lat), lon: String(g.lon), name: g.name, hours: String(hours), day,
            });
            const r = await fetch(`${API_URL}/forecast?${qs.toString()}`);
            if (!r.ok) return;
            const j = await r.json();
            if (j.best_slot) {
              updates[g.id] = {
                verdict: j.best_slot.verdict, q10: j.best_slot.pm25.q10,
                q50: j.best_slot.pm25.q50, q90: j.best_slot.pm25.q90, confidence: j.best_slot.confidence,
              };
            }
          } catch { /* ignore */ }
        })
      );
      if (!cancelled && Object.keys(updates).length) {
        setNearbySummaries((prev) => ({ ...prev, ...updates }));
      }
    })();
    return () => { cancelled = true; };
  }, [isGlobalCity, nearbyGrounds.map((g) => g.id).join(","), hours, day]);

  const handleLocationChange = (newLocId) => {
    setGpsStatus("");
    setSearchResults([]);
    setSearchError("");
    setLocId(newLocId);
    const ncr = NCR_LOCATIONS.find((l) => l.id === newLocId);
    if (ncr) {
      const nearest = findNearbyGrounds(ncr.lat, ncr.lon, 1)[0];
      if (nearest) setSelectedGroundId(nearest.id);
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
        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        const inNcr = lat >= 28.1 && lat <= 29.4 && lon >= 76.5 && lon <= 77.8;
        setCustomPlace({
          id: "gps", label: "Your GPS Location",
          group: inNcr ? "Delhi-NCR" : "Global CAMS", lat, lon, isGlobal: !inNcr,
        });
        setLocId("gps");
        if (inNcr) {
          const nearest = findNearbyGrounds(lat, lon, 1)[0];
          if (nearest) setSelectedGroundId(nearest.id);
        }
        setGpsStatus(inNcr ? "Using your location in Delhi-NCR" : "Using your location (Global CAMS preview)");
      },
      () => setGpsStatus("Location access denied — pick a city from the list."),
      { timeout: 8000 }
    );
  };

  const handleSearchCity = async (e) => {
    e.preventDefault();
    const q = searchQuery.trim();
    if (q.length < 2) return;
    setSearching(true);
    setSearchError("");
    setSearchResults([]);
    try {
      const res = await fetch(
        `https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(q)}&country=IN&count=5&language=en&format=json`
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json = await res.json();
      const hits = (json.results || []).filter((r) => r.country_code === "IN");
      if (!hits.length) setSearchError("No Indian city found. Try another spelling.");
      setSearchResults(hits);
    } catch {
      setSearchError("City search unavailable — pick one from the dropdown.");
    } finally {
      setSearching(false);
    }
  };

  const handlePickSearchedCity = (hit) => {
    const inNcr = hit.latitude >= 28.2 && hit.latitude <= 29.3 && hit.longitude >= 76.6 && hit.longitude <= 77.7;
    setCustomPlace({
      id: `city_${hit.id}`, label: hit.name, group: hit.admin1 || "India",
      lat: hit.latitude, lon: hit.longitude, isGlobal: !inNcr,
    });
    setLocId("custom");
    setSearchResults([]);
    setSearchQuery("");
    if (inNcr) {
      const nearest = findNearbyGrounds(hit.latitude, hit.longitude, 1)[0];
      if (nearest) setSelectedGroundId(nearest.id);
    }
  };

  const ageMin = data?.issued_at
    ? Math.max(0, Math.round((Date.now() - new Date(data.issued_at).getTime()) / 60000))
    : null;
  const isStale = Boolean(data?.source === "cams_fallback" || data?.stale);
  const usingGlobal = Boolean(isGlobalCity || data?.source === "cams_global");

  return (
    <main className="app">
      {/* Wide Modern Header Bar */}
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
                : "Cricket practice air quality planner"}
              <span className={`mode-badge ${usingGlobal ? "global" : "local"}`}>
                {usingGlobal ? "Global CAMS" : "Local AI Model"}
              </span>
            </p>
          </div>
        </div>
        <div className="header-actions">
          <nav className="view-tabs" aria-label="Dashboard mode">
            <button className={view === "simple" ? "active" : ""} onClick={() => setView("simple")}>
              {lang === "hi" ? "आसान दृश्य" : "Simple View"}
            </button>
            <button className={view === "tech" ? "active" : ""} onClick={() => setView("tech")}>
              {lang === "hi" ? "तकनीकी डेटा" : "Tech Details"}
            </button>
          </nav>
          <button className="lang-btn" onClick={() => setLang(lang === "en" ? "hi" : "en")}>
            {lang === "en" ? "हिन्दी" : "EN"}
          </button>
        </div>
      </header>

      {/* Responsive 2-Column Top Grid: Controls | Hero Verdict Card */}
      <div className="top-grid">
        <section className="card controls">
          <div>
            <label htmlFor="location-select">
              {lang === "hi" ? "1. इलाका या शहर चुनें" : "1. Choose area or Indian city"}
            </label>
            <div className="loc-row">
              <select id="location-select" value={locId} onChange={(e) => handleLocationChange(e.target.value)}>
                {customPlace && (locId === "custom" || locId === "gps") && (
                  <option value={locId}>{customPlace.label} — {customPlace.group}</option>
                )}
                <optgroup label="Delhi-NCR (Custom Trained LightGBM AI Model)">
                  {NCR_LOCATIONS.map((l) => (
                    <option key={l.id} value={l.id}>{l.label} — {l.group}</option>
                  ))}
                </optgroup>
                <optgroup label="Other Indian Cities (Global CAMS Preview)">
                  {INDIA_CITIES.map((c) => (
                    <option key={c.id} value={c.id}>{c.label} — {c.group}</option>
                  ))}
                </optgroup>
              </select>
              <button type="button" className="gps-btn" onClick={handleUseGps}>
                {lang === "hi" ? "GPS" : "Use GPS"}
              </button>
            </div>
            {gpsStatus && <div style={{ fontSize: "0.75rem", color: "#475569", marginTop: 4 }}>{gpsStatus}</div>}
          </div>

          <form onSubmit={handleSearchCity}>
            <label htmlFor="city-search">
              {lang === "hi" ? "या भारत का कोई भी शहर खोजें" : "Or search any city in India"}
            </label>
            <div className="search-row">
              <input
                id="city-search"
                type="text"
                placeholder="e.g. Indore, Surat, Shillong, Dehradun..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              <button type="submit" className="gps-btn" disabled={searching}>
                {searching ? "..." : "Search"}
              </button>
            </div>
            {searchError && <div style={{ fontSize: "0.75rem", color: "#b91c1c", marginTop: 4 }}>{searchError}</div>}
            {searchResults.length > 0 && (
              <div className="search-results">
                {searchResults.map((hit) => (
                  <button type="button" key={hit.id} className="search-chip" onClick={() => handlePickSearchedCity(hit)}>
                    {hit.name}{hit.admin1 ? `, ${hit.admin1}` : ""}
                  </button>
                ))}
              </div>
            )}
          </form>

          {!isGlobalCity && (
            <div>
              <label htmlFor="ground-select">
                {lang === "hi" ? "2. मैदान चुनें (14 दिल्ली-NCR मैदान)" : "2. Pick a cricket ground (14 Delhi-NCR venues)"}
              </label>
              <select id="ground-select" value={selectedGround.id} onChange={(e) => setSelectedGroundId(e.target.value)}>
                <optgroup label={`Nearest to ${activeLocation.label}`}>
                  {nearbyGrounds.map((g) => (
                    <option key={g.id} value={g.id}>{g.name} ({g.distanceKm.toFixed(1)} km away)</option>
                  ))}
                </optgroup>
                <optgroup label="All other Delhi-NCR grounds">
                  {PRACTICE_GROUNDS.filter((g) => !nearbyGrounds.some((n) => n.id === g.id)).map((g) => (
                    <option key={g.id} value={g.id}>{g.name} — {g.area}</option>
                  ))}
                </optgroup>
              </select>
            </div>
          )}

          <div className="row-2">
            <div>
              <label>{lang === "hi" ? "सत्र अवधि" : "Practice length"}</label>
              <div className="seg">
                {[1, 2, 3].map((d) => (
                  <button key={d} className={hours === d ? "active" : ""} onClick={() => setHours(d)}>{d}h</button>
                ))}
              </div>
            </div>
            <div>
              <label>{lang === "hi" ? "किस दिन?" : "Which day?"}</label>
              <div className="seg">
                <button className={day === "today" ? "active" : ""} onClick={() => setDay("today")}>{lang === "hi" ? "आज" : "Today"}</button>
                <button className={day === "tomorrow" ? "active" : ""} onClick={() => setDay("tomorrow")}>{lang === "hi" ? "कल" : "Tomorrow"}</button>
              </div>
            </div>
          </div>

          {usingGlobal && (
            <div className="suggest-box">
              <strong>Global Forecast Preview (CAMS):</strong> Showing ~45 km city-level forecast for {activeLocation.label}. Our custom LightGBM model stays untouched for Delhi-NCR.
              <div>
                <button type="button" className="back-btn" onClick={() => handleLocationChange("sonipat")}>
                  ← Back to Delhi-NCR (Local AI Model)
                </button>
              </div>
            </div>
          )}

          {!usingGlobal && (activeLocation.outsideCore || selectedGround.outsideCore) && (
            <div className="suggest-box warn">
              <strong>Heads up:</strong> Outside our 6-station core training zone — fuses 2 closest sensors (check trust badge).
            </div>
          )}
        </section>

        {/* Right side: Big Hero Card + Visual Air Score Meter */}
        <div>
          {loading ? (
            <div className="skeleton" style={{ height: "100%", minHeight: 260 }} />
          ) : error ? (
            <div className="banner error" style={{ height: "100%" }}>
              <span>{error}</span>
              <button onClick={() => loadSelected(selectedGround)}>Retry</button>
            </div>
          ) : data ? (
            <HeroVerdictCard data={data} lang={lang} selectedGround={selectedGround} hours={hours} />
          ) : null}
        </div>
      </div>

      {isStale && (
        <div className="banner">
          Sensor readings are over 6 hours old — using the latest available model forecast with low trust.
        </div>
      )}

      {!loading && !error && data && (data.stations || []).length > 0 && (
        view === "simple" ? (
          <SimpleDashboard
            data={data}
            lang={lang}
            selectedGround={selectedGround}
            nearbyGrounds={nearbyGrounds}
            onSelectGround={(g) => setSelectedGroundId(g.id)}
            nearbySummaries={nearbySummaries}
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
        )
      )}

      <footer className="footer">
        <p>
          These thresholds (Safe to Play / Play Light / Skip Outdoor) are design choices for a practice planner, not medical advice. CPCB bands are officially defined for 24-hour averages; hourly use is an approximation.
        </p>
        <p>Data credits: OpenAQ and its providers · Open-Meteo (CC BY 4.0) · CAMS · NASA FIRMS</p>
        <p>
          <a href="https://github.com/sammyiqbal/FogMode-AWS" target="_blank" rel="noreferrer">GitHub Repository</a>
          {" "}·{" "}
          <a href="https://github.com/sammyiqbal/FogMode-AWS/blob/main/reports/Clear_Air_Window_IEEE_Report.pdf" target="_blank" rel="noreferrer">IEEE PDF Report</a>
          {" "}· Powered by AWS (SageMaker-ready, Lambda, DynamoDB, S3, API Gateway, Amplify)
        </p>
      </footer>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
