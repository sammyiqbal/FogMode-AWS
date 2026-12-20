// Real coordinates for Delhi-NCR areas & configured practice grounds (matching config/grounds.json)

export const GROUNDS_META = {
  A: {
    id: "A",
    name: "Sonipat Campus Ground",
    shortName: "Sonipat Campus",
    area: "Sonipat, Haryana",
    lat: 28.99,
    lon: 77.02,
  },
  B: {
    id: "B",
    name: "North Delhi / DTU Ground",
    shortName: "North Delhi / DTU",
    area: "Rohini–DTU, Delhi",
    lat: 28.745,
    lon: 77.115,
  },
  C: {
    id: "C",
    name: "Narela–Alipur Ground",
    shortName: "Narela–Alipur",
    area: "Outer North Delhi",
    lat: 28.819,
    lon: 77.127,
  },
};

export const NCR_LOCATIONS = [
  { id: "sonipat", label: "Sonipat City", group: "Haryana", lat: 28.9931, lon: 77.0151 },
  { id: "murthal", label: "Murthal", group: "Haryana", lat: 29.0272, lon: 77.0621 },
  { id: "kundli", label: "Kundli / Singhu Border", group: "Haryana / Delhi", lat: 28.8673, lon: 77.1243 },
  { id: "narela", label: "Narela", group: "North Delhi", lat: 28.8527, lon: 77.0929 },
  { id: "alipur", label: "Alipur", group: "North Delhi", lat: 28.7972, lon: 77.1331 },
  { id: "bawana", label: "Bawana", group: "North Delhi", lat: 28.7997, lon: 77.0329 },
  { id: "dtu", label: "DTU / Shahbad Daulatpur", group: "North Delhi", lat: 28.7501, lon: 77.1113 },
  { id: "rohini", label: "Rohini", group: "North Delhi", lat: 28.7325, lon: 77.1199 },
  { id: "pitampura", label: "Pitampura / Shalimar Bagh", group: "NW Delhi", lat: 28.7041, lon: 77.1310 },
  { id: "civil_lines", label: "Civil Lines / Model Town", group: "Central-North Delhi", lat: 28.6814, lon: 77.2227 },
  { id: "central", label: "Connaught Place / Central Delhi", group: "Central Delhi", lat: 28.6315, lon: 77.2167 },
  { id: "dwarka", label: "Dwarka", group: "West Delhi", lat: 28.5921, lon: 77.0460 },
  { id: "gurugram", label: "Gurugram (outside core zone)", group: "NCR", lat: 28.4595, lon: 77.0266, outsideCore: true },
  { id: "noida", label: "Noida (outside core zone)", group: "NCR", lat: 28.5355, lon: 77.3910, outsideCore: true },
];

export function haversineKm(lat1, lon1, lat2, lon2) {
  const R = 6371.0088;
  const toRad = (d) => (d * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)));
}

export function groundDistancesFrom(lat, lon) {
  const out = {};
  for (const [id, g] of Object.entries(GROUNDS_META)) {
    out[id] = haversineKm(lat, lon, g.lat, g.lon);
  }
  return out;
}

/**
 * Pick the best recommended ground for a chosen user location + live forecasts.
 * Balances air quality (primary) and practical distance (1.2 µg/m³ per km penalty).
 */
export function recommendGroundForLocation(lat, lon, otherGrounds = []) {
  const dists = groundDistancesFrom(lat, lon);
  const nearestId = Object.entries(dists).sort((a, b) => a[1] - b[1])[0][0];

  if (!otherGrounds.length) {
    return {
      recommendedId: nearestId,
      nearestId,
      distances: dists,
      reason: `Closest practice ground is ${GROUNDS_META[nearestId].shortName} (${dists[nearestId].toFixed(1)} km away).`,
    };
  }

  const scored = otherGrounds.map((g) => {
    const dist = dists[g.ground_id] ?? 0;
    const airScore = Number(g.q50);
    // Light distance nudge so a cleaner ground nearby wins over one very far unless air is much cleaner
    const combined = airScore + dist * 1.2;
    return { ...g, distanceKm: dist, combined };
  });
  scored.sort((a, b) => a.combined - b.combined);
  const best = scored[0];
  const nearest = scored.find((g) => g.ground_id === nearestId) || scored[0];

  let reason;
  if (best.ground_id === nearest.ground_id) {
    reason = `${GROUNDS_META[best.ground_id].shortName} is both closest (${best.distanceKm.toFixed(1)} km away) and has the best balance of cleaner air today.`;
  } else {
    const airDiff = Math.round(nearest.q50 - best.q50);
    reason =
      airDiff > 10
        ? `Closest is ${GROUNDS_META[nearest.ground_id].shortName} (${nearest.distanceKm.toFixed(1)} km), but ${GROUNDS_META[best.ground_id].shortName} (${best.distanceKm.toFixed(1)} km away) has noticeably cleaner air right now.`
        : `${GROUNDS_META[best.ground_id].shortName} (${best.distanceKm.toFixed(1)} km) is recommended as the best balance of air quality and distance.`;
  }

  return { recommendedId: best.ground_id, nearestId, distances: dists, reason, scored };
}

export const ABLATION_ROWS = [
  { variant: "Full model (raw baseline)", features: 71, mae24: 45.58, delta24: 0.0, cov24: 61.5 },
  { variant: "Without neighbours (spatial + upwind)", features: 67, mae24: 49.42, delta24: +3.84, cov24: 61.7 },
  { variant: "Without CAMS global forecast", features: 70, mae24: 49.01, delta24: +3.43, cov24: 63.2 },
  { variant: "Without freshness / quality features", features: 68, mae24: 48.71, delta24: +3.13, cov24: 61.0 },
  { variant: "Without NASA FIRMS fire hotspots", features: 65, mae24: 48.17, delta24: +2.59, cov24: 55.7 },
  { variant: "Without weather features*", features: 45, mae24: 44.10, delta24: -1.48, cov24: 69.1 },
];

export function plainAirBand(pm25) {
  const v = Number(pm25);
  if (v <= 30) return { label: "Clean Air", color: "#15803d", tip: "Very good for outdoor sports" };
  if (v <= 60) return { label: "Good Air", color: "#16a34a", tip: "Safe for normal practice" };
  if (v <= 90) return { label: "Moderate Air", color: "#b45309", tip: "Okay for lighter practice" };
  if (v <= 120) return { label: "Poor Air", color: "#d97706", tip: "Keep it short with breaks" };
  if (v <= 250) return { label: "Heavy Smog", color: "#b91c1c", tip: "Best to move indoors" };
  return { label: "Severe Smog", color: "#7f1d1d", tip: "Avoid outdoor exercise" };
}

export function friendlyVerdict(verdict, lang = "en") {
  const v = (verdict || "").toLowerCase();
  if (v === "go") {
    return lang === "hi"
      ? { pill: "खेलने के लिए सुरक्षित", cls: "go", emoji: "✓", msg: "सामान्य प्रैक्टिस के लिए हवा ठीक है।" }
      : { pill: "Safe to Play", cls: "go", emoji: "✓", msg: "Air looks good for a normal practice session." };
  }
  if (v.includes("light")) {
    return lang === "hi"
      ? { pill: "हल्की प्रैक्टिस करें", cls: "light", emoji: "!", msg: "सत्र छोटा रखें, तेज़ दौड़ कम करें और बीच में ब्रेक लें।" }
      : { pill: "Play Light", cls: "light", emoji: "!", msg: "Keep practice shorter and lower intensity, with water breaks." };
  }
  return lang === "hi"
    ? { pill: "बाहर न खेलें", cls: "avoid", emoji: "✕", msg: "स्मॉग ज़्यादा है — इनडोर अभ्यास करें या दूसरा दिन चुनें।" }
    : { pill: "Skip Outdoor", cls: "avoid", emoji: "✕", msg: "Smog is heavy — move indoors or pick a cleaner day." };
}

export function friendlyTrust(label, lang = "en") {
  const l = (label || "").toLowerCase();
  if (l === "high") {
    return lang === "hi"
      ? { text: "उच्च भरोसा · ताज़ा नज़दीकी डेटा", cls: "trust-high" }
      : { text: "High trust · fresh nearby sensor", cls: "trust-high" };
  }
  if (l === "medium") {
    return lang === "hi"
      ? { text: "मध्यम भरोसा · डेटा थोड़ा पुराना है", cls: "trust-med" }
      : { text: "Medium trust · data slightly delayed", cls: "trust-med" };
  }
  return lang === "hi"
    ? { text: "कम भरोसा · सेंसर डेटा पुराना या दूर है", cls: "trust-low" }
    : { text: "Low trust · sensor is delayed or far", cls: "trust-low" };
}
