// Real verified coordinates for 14 Delhi-NCR cricket grounds & sports complexes
// plus 14 selectable Delhi-NCR areas for "Find grounds near me".

export const PRACTICE_GROUNDS = [
  { id: "dcrust_murthal", name: "DCRUST Ground, Murthal", shortName: "DCRUST Murthal", area: "Murthal, Sonipat", lat: 29.0272, lon: 77.0622 },
  { id: "sonipat_campus", name: "Sonipat Campus Ground", shortName: "Sonipat Campus", area: "Sonipat, Haryana", lat: 28.9900, lon: 77.0200 },
  { id: "narela_alipur", name: "Narela–Alipur Ground", shortName: "Narela–Alipur", area: "Outer North Delhi", lat: 28.8190, lon: 77.1270 },
  { id: "bawana_complex", name: "Rajiv Gandhi Sports Complex", shortName: "Bawana Complex", area: "Bawana, Delhi", lat: 28.8022, lon: 77.0285 },
  { id: "dtu_ground", name: "DTU Sports Ground", shortName: "DTU Ground", area: "Shahbad / North Delhi", lat: 28.7501, lon: 77.1113 },
  { id: "dda_rohini", name: "DDA Sports Complex, Rohini", shortName: "DDA Rohini", area: "Rohini, Delhi", lat: 28.7114, lon: 77.1297 },
  { id: "chhatrasal", name: "Chhatrasal Stadium", shortName: "Chhatrasal", area: "Model Town, Delhi", lat: 28.7038, lon: 77.1874 },
  { id: "roshanara", name: "Roshanara Club Ground", shortName: "Roshanara Club", area: "Civil Lines, Delhi", lat: 28.6745, lon: 77.1954 },
  { id: "yamuna_complex", name: "Yamuna Sports Complex", shortName: "Yamuna Complex", area: "Surajmal Vihar, East Delhi", lat: 28.6631, lon: 77.3119 },
  { id: "arun_jaitley", name: "Arun Jaitley Stadium", shortName: "Arun Jaitley", area: "Central Delhi (ITO)", lat: 28.6378, lon: 77.2431 },
  { id: "siri_fort", name: "Siri Fort Sports Complex", shortName: "Siri Fort", area: "South Delhi", lat: 28.5521, lon: 77.2193 },
  { id: "dda_dwarka", name: "DDA Sports Complex, Dwarka Sec-11", shortName: "DDA Dwarka", area: "Dwarka, West Delhi", lat: 28.5911, lon: 77.0515 },
  { id: "tau_devi_lal", name: "Tau Devi Lal Stadium", shortName: "Tau Devi Lal", area: "Gurugram, Haryana", lat: 28.4422, lon: 77.0364, outsideCore: true },
  { id: "noida_stadium", name: "Noida Stadium, Sec-21A", shortName: "Noida Stadium", area: "Noida, UP", lat: 28.5894, lon: 77.3395, outsideCore: true },

  // Major Indian Cities — real verified venues (city-level CAMS ~45 km grid)
  { id: "chinnaswamy", name: "M. Chinnaswamy Stadium", shortName: "Chinnaswamy", area: "Bengaluru, Karnataka", lat: 12.9788, lon: 77.5995, isGlobal: true },
  { id: "ksca_alur", name: "KSCA Cricket Grounds, Alur", shortName: "KSCA Alur", area: "Bengaluru, Karnataka", lat: 13.0881, lon: 77.4479, isGlobal: true },
  { id: "wankhede", name: "Wankhede Stadium", shortName: "Wankhede", area: "Mumbai, Maharashtra", lat: 18.9389, lon: 72.8258, isGlobal: true },
  { id: "brabourne", name: "Brabourne Stadium", shortName: "Brabourne", area: "Mumbai, Maharashtra", lat: 18.9322, lon: 72.8247, isGlobal: true },
  { id: "dy_patil", name: "DY Patil Stadium", shortName: "DY Patil", area: "Navi Mumbai, Maharashtra", lat: 19.0419, lon: 73.0267, isGlobal: true },
  { id: "eden_gardens", name: "Eden Gardens", shortName: "Eden Gardens", area: "Kolkata, West Bengal", lat: 22.5646, lon: 88.3433, isGlobal: true },
  { id: "salt_lake", name: "Salt Lake Stadium", shortName: "Salt Lake", area: "Kolkata, West Bengal", lat: 22.5690, lon: 88.4090, isGlobal: true },
  { id: "chepauk", name: "M. A. Chidambaram Stadium (Chepauk)", shortName: "Chepauk", area: "Chennai, Tamil Nadu", lat: 13.0628, lon: 80.2794, isGlobal: true },
  { id: "narendra_modi", name: "Narendra Modi Stadium", shortName: "Narendra Modi", area: "Ahmedabad, Gujarat", lat: 23.0914, lon: 72.5972, isGlobal: true },
  { id: "sawai_mansingh", name: "Sawai Mansingh Stadium", shortName: "Sawai Mansingh", area: "Jaipur, Rajasthan", lat: 26.8940, lon: 75.8032, isGlobal: true },
  { id: "uppal_hyd", name: "Rajiv Gandhi Intl Cricket Stadium", shortName: "Uppal Stadium", area: "Hyderabad, Telangana", lat: 17.4064, lon: 78.5503, isGlobal: true },
  { id: "gymkhana_hyd", name: "Secunderabad Gymkhana Ground", shortName: "Gymkhana", area: "Hyderabad, Telangana", lat: 17.4447, lon: 78.4892, isGlobal: true },
  { id: "mca_pune", name: "MCA Stadium, Gahunje", shortName: "MCA Pune", area: "Pune, Maharashtra", lat: 18.6744, lon: 73.7067, isGlobal: true },
  { id: "poona_club", name: "Poona Club Ground", shortName: "Poona Club", area: "Pune, Maharashtra", lat: 18.5233, lon: 73.8794, isGlobal: true },
  { id: "ekana_lko", name: "BRSABV Ekana Cricket Stadium", shortName: "Ekana Stadium", area: "Lucknow, UP", lat: 26.8111, lon: 81.0169, isGlobal: true },
  { id: "pca_mohali", name: "PCA Stadium, Mohali", shortName: "PCA Mohali", area: "Chandigarh / Mohali", lat: 30.7256, lon: 76.7258, isGlobal: true },
  { id: "jln_kochi", name: "Jawaharlal Nehru Stadium", shortName: "JLN Kochi", area: "Kochi, Kerala", lat: 9.9972, lon: 76.3011, isGlobal: true },
  { id: "fatorda_goa", name: "Fatorda Stadium (JLN)", shortName: "Fatorda Goa", area: "Margao, Goa", lat: 15.2895, lon: 73.9624, isGlobal: true },
];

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
  { id: "east_delhi", label: "East Delhi / Anand Vihar", group: "East Delhi", lat: 28.6469, lon: 77.3160 },
  { id: "south_delhi", label: "South Delhi / Hauz Khas", group: "South Delhi", lat: 28.5494, lon: 77.2001 },
  { id: "dwarka", label: "Dwarka", group: "West Delhi", lat: 28.5921, lon: 77.0460 },
  { id: "gurugram", label: "Gurugram (outside core zone)", group: "NCR", lat: 28.4595, lon: 77.0266, outsideCore: true },
  { id: "noida", label: "Noida (outside core zone)", group: "NCR", lat: 28.5355, lon: 77.3910, outsideCore: true },
];

export const INDIA_CITIES = [
  { id: "in_bengaluru", label: "Bengaluru", group: "Karnataka", lat: 12.9716, lon: 77.5946, isGlobal: true },
  { id: "in_kochi", label: "Kochi", group: "Kerala", lat: 9.9312, lon: 76.2673, isGlobal: true },
  { id: "in_chennai", label: "Chennai", group: "Tamil Nadu", lat: 13.0827, lon: 80.2707, isGlobal: true },
  { id: "in_hyderabad", label: "Hyderabad", group: "Telangana", lat: 17.3850, lon: 78.4867, isGlobal: true },
  { id: "in_pune", label: "Pune", group: "Maharashtra", lat: 18.5204, lon: 73.8567, isGlobal: true },
  { id: "in_mumbai", label: "Mumbai", group: "Maharashtra", lat: 19.0760, lon: 72.8777, isGlobal: true },
  { id: "in_goa", label: "Panaji (Goa)", group: "Goa", lat: 15.4909, lon: 73.8278, isGlobal: true },
  { id: "in_ahmedabad", label: "Ahmedabad", group: "Gujarat", lat: 23.0225, lon: 72.5714, isGlobal: true },
  { id: "in_jaipur", label: "Jaipur", group: "Rajasthan", lat: 26.9124, lon: 75.7873, isGlobal: true },
  { id: "in_chandigarh", label: "Chandigarh", group: "Punjab / Haryana", lat: 30.7333, lon: 76.7794, isGlobal: true },
  { id: "in_lucknow", label: "Lucknow", group: "Uttar Pradesh", lat: 26.8467, lon: 80.9462, isGlobal: true },
  { id: "in_kolkata", label: "Kolkata", group: "West Bengal", lat: 22.5726, lon: 88.3639, isGlobal: true },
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

export function findNearbyGrounds(lat, lon, limit = 4, maxDistKm = 60) {
  return PRACTICE_GROUNDS.map((g) => ({
    ...g,
    distanceKm: haversineKm(lat, lon, g.lat, g.lon),
  }))
    .filter((g) => g.distanceKm <= maxDistKm)
    .sort((a, b) => a.distanceKm - b.distanceKm)
    .slice(0, limit);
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
