import csv
import json
import math
import re
import unicodedata
import hashlib
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional
from datetime import datetime, timedelta
from bisect import bisect_right
import os

import pdfplumber
from flask import Flask, jsonify, request, send_from_directory

app = Flask(__name__)

# ===================== PATHS =====================

BASE_DIR = Path(__file__).parent
DATA_ROOT = Path(os.environ.get("DATA_ROOT", BASE_DIR / "datas" / "data"))
GAME_ROOT = DATA_ROOT / "game"

CACHE_DIR = Path(__file__).parent / "cache_stats"
CACHE_DIR.mkdir(exist_ok=True)

CACHE_POS_DIR = Path(__file__).parent / "cache_positions"
CACHE_POS_DIR.mkdir(exist_ok=True)

CACHE_TRACK_DIR = Path(__file__).parent / "cache_tracking"
CACHE_TRACK_DIR.mkdir(exist_ok=True)

POSTE_INDEX_PATH = CACHE_POS_DIR / "_poste_index.json"
POSTE_INDEX_LOCK = CACHE_POS_DIR / "_poste_index.lock"

# ✅ fichier goals manuel (Date;Scorer;Minute)
GOALS_CSV_PATH = Path(__file__).parent / "Goals_Goalscorers_and_Minutes.csv"

# Cache RAM
GOALS_CACHE: Optional[List[Dict[str, Any]]] = None

# ===================== ANONYMISATION NOMS JOUEURS =====================

ANON_NAMES_PATH = CACHE_POS_DIR / "_anon_player_names.json"
ANON_SALT = "90+DATA::ANON::v1"  # change-le si tu veux régénérer tous les pseudos

REAL_PLAYERS_PATH = CACHE_POS_DIR / "_players_real_by_match.json"

_REAL_BY_MATCH: Dict[str, Dict[str, Dict[str, str]]] = {}  # match -> {sensor:{position,name}}

def _load_real_players_store() -> None:
    global _REAL_BY_MATCH
    if REAL_PLAYERS_PATH.exists():
        try:
            data = json.loads(REAL_PLAYERS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _REAL_BY_MATCH = data
        except Exception:
            _REAL_BY_MATCH = {}

def _save_real_players_store() -> None:
    try:
        REAL_PLAYERS_PATH.write_text(json.dumps(_REAL_BY_MATCH, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass

def get_real_players_for_match(match: str) -> Dict[str, Dict[str, str]]:
    """
    Renvoie le mapping 'réel' (depuis PDF) {sensor:{position,name}}.
    Stocké séparément pour pouvoir remapper les buteurs du CSV -> pseudo.
    """
    match = (match or "").strip()
    if not match:
        return {}

    if not _REAL_BY_MATCH:
        _load_real_players_store()

    if match in _REAL_BY_MATCH and isinstance(_REAL_BY_MATCH.get(match), dict):
        return _REAL_BY_MATCH[match]

    pdf_path = find_overall_pdf(match)
    if not pdf_path:
        _REAL_BY_MATCH[match] = {}
        _save_real_players_store()
        return {}

    mapping = extract_players_from_pdf(pdf_path)  # ✅ réels
    _REAL_BY_MATCH[match] = mapping or {}
    _save_real_players_store()
    return _REAL_BY_MATCH[match]

def _norm_name_key(s: str) -> str:
    """
    Normalise fort pour matcher scorer CSV <-> nom PDF.
    Ex: "Alves L." == "ALVES L" == "ALVES   L."
    """
    s = (s or "").strip()
    s = s.replace("’", "'")
    s = _strip_accents(s)
    s = s.upper()
    s = re.sub(r"[^\w\s]", " ", s)   # enlève ponctuation (.,',- etc)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def anonymized_name_for_key(key: str) -> str:
    """
    Pseudo stable pour une clé quelconque (ex: scorer inconnu).
    On préfixe pour éviter collision avec sensors.
    """
    key = (key or "").strip()
    if not key:
        return "JOUEUR X."
    # On réutilise la même mécanique que les sensors mais en forçant une clé unique
    return anonymized_name_for_sensor(f"NAME::{key}")



# Liste de noms (format NOM P.) – assez large pour limiter les collisions
ANON_LASTNAMES = [
    "MARTIN","BERNARD","THOMAS","PETIT","ROBERT","RICHARD","DURAND","DUBOIS","MOREAU","LAURENT",
    "SIMON","MICHEL","LEFEBVRE","LEROY","ROUX","DAVID","BERTRAND","MOREL","FOURNIER","GIRARD",
    "BONNET","DUPONT","LAMBERT","FONTAINE","ROUSSEAU","VINCENT","MULLER","LEFEVRE","FAURE","ANDRE",
    "MERCIER","BLANC","GUERIN","BOYER","GARNIER","CHEVALIER","FRANCOIS","LEGRAND","GAUTHIER","GARCIA",
    "PERRIN","ROBIN","CLEMENT","MORIN","NICOLAS","HENRY","ROUSSEL","MATHIEU","GAUTIER","MASSON",
    "MARCHAND","DUMONT","MARIE","LEMAIRE","NOEL","MEUNIER","DUPUIS","BRUN","BLANCHARD","GIRAUD",
    "JOLY","RIVIERE","LUCAS","BRUNET","GAILLARD","BARBIER","ARNAUD","MARTINEZ","GERARD","ROCHE",
    "RENARD","SCHMITT","ROY","LENOIR","COLIN","VIDAL","CARON","PICARD","ROGER","FABRE",
    "AUBERT","LECLERC","BOUCHER","DURANT","DUSSERT","FLEURY","LAUNAY","PASCAL","BENOIT","REMY",
    "PAGES","GAZEAU","DANIEL","DUVAL","PEREZ","GOMEZ","HUMBERT","BRETON","MAILLET","MACE",
    "LEMOINE","OLIVIER","DIAZ","LOPEZ","ALVAREZ","SANCHEZ","RUIZ","COSTA","FERREIRA","PEREIRA",
    "SILVA","GONCALVES","MENDES","RODRIGUES","CARVALHO","MOREIRA","NUNES","SOARES","ALMEIDA","TEIXEIRA",
    "FISCHER","WEBER","MEYER","WAGNER","SCHNEIDER","HUBER","KELLER","HOFER","BAUER","STEINER",
    "ROSSI","FERRARI","ESPOSITO","BIANCHI","ROMANO","COLOMBO","RICCI","MARINO","GRECO","CONTI",
    "SMITH","BROWN","JONES","TAYLOR","WILSON","DAVIES","EVANS","THOMPSON","WHITE","HALL",
    "KIM","LEE","PARK","CHOI","KANG","JUNG","HAN","LIM","YOO","SHIN",
    "NOVAK","KOWALSKI","NOWAK","WISNIEWSKI","KOVACS","HORVAT","POPOVIC","IVANOV","PETROV","SMIRNOV",
    "HANSEN","JOHANSEN","OLSEN","LARSEN","ANDERSEN","NIELSEN","SVENSSON","ERIKSSON","KARLSSON","LIND",
    "KAPLAN","COHEN","LEVY","GOLDMAN","BENSAID","HADDAD","MANSOUR","KHALIL","SAID","ELMAS",
    "KADIR","YILMAZ","KAYA","DEMIR","AKSOY","OZTURK","ARSLAN","CETIN","AYDIN","DOGAN",
]

ANON_INITIALS = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")

# En mémoire
_ANON_MAP: Dict[str, str] = {}
_ANON_USED: Dict[str, str] = {}  # name -> sensor


def _load_anon_map() -> None:
    global _ANON_MAP, _ANON_USED
    if ANON_NAMES_PATH.exists():
        try:
            data = json.loads(ANON_NAMES_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _ANON_MAP = {str(k): str(v) for k, v in data.items()}
        except Exception:
            _ANON_MAP = {}
    _ANON_USED = {v: k for k, v in _ANON_MAP.items()}


def _save_anon_map() -> None:
    try:
        ANON_NAMES_PATH.write_text(json.dumps(_ANON_MAP, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _stable_hash_int(s: str) -> int:
    h = hashlib.sha256(s.encode("utf-8")).digest()
    return int.from_bytes(h[:8], "big", signed=False)


def anonymized_name_for_sensor(sensor: str) -> str:
    """
    Retourne un nom pseudo-anonyme stable par sensor.
    Format: NOM P.
    """
    sensor = (sensor or "").strip()
    if not sensor:
        return "JOUEUR X."

    if not _ANON_MAP:
        _load_anon_map()

    if sensor in _ANON_MAP:
        return _ANON_MAP[sensor]

    # Génération pseudo + gestion collisions (persistée)
    nonce = 0
    while True:
        x = _stable_hash_int(f"{ANON_SALT}|{sensor}|{nonce}")
        last = ANON_LASTNAMES[x % len(ANON_LASTNAMES)]
        ini = ANON_INITIALS[(x >> 16) % len(ANON_INITIALS)]
        cand = f"{last} {ini}."

        if cand not in _ANON_USED or _ANON_USED.get(cand) == sensor:
            _ANON_MAP[sensor] = cand
            _ANON_USED[cand] = sensor
            _save_anon_map()
            return cand

        nonce += 1


def _anonymize_players_mapping(mp: Dict[str, Dict[str, str]]) -> Dict[str, Dict[str, str]]:
    """
    Prend un mapping {sensor: {position, name}} et remplace name par pseudo stable.
    """
    out: Dict[str, Dict[str, str]] = {}
    for sensor, info in (mp or {}).items():
        s = str(sensor).zfill(2) if str(sensor).isdigit() else str(sensor)
        out[s] = {
            "position": (info or {}).get("position", ""),
            "name": anonymized_name_for_sensor(s),
        }
    return out


# ===================== CONSTANTES PHYSIO =====================

MAX_SPEED_MS = 11.0
MOVING_SPEED_MS = 0.5
HIGH_SPEED_MS = 5.5
SPRINT_SPEED_MS = 7.0
STRONG_ACCEL_MS2 = 2.0
STRONG_DECEL_MS2 = -2.0
SPEED_SMOOTH_S = 0.20

# ===================== HELPERS =====================

def _strip_accents(s: str) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s)
    return "".join([c for c in s if not unicodedata.combining(c)])


def _parse_match_date(match_name: str) -> Optional[datetime]:
    # match_name attendu: "DD_MM_YYYY"
    try:
        return datetime.strptime(match_name, "%d_%m_%Y")
    except Exception:
        return None


def list_matches() -> List[str]:
    if not GAME_ROOT.exists():
        return []

    matches = [p.name for p in GAME_ROOT.iterdir() if p.is_dir()]
    matches.sort(key=lambda m: (_parse_match_date(m) is None, _parse_match_date(m) or datetime.max))
    return matches


def list_players(match: str) -> List[str]:
    match_dir = GAME_ROOT / match
    if not match_dir.exists():
        return []
    players = []
    for f in match_dir.glob("*.csv"):
        if f.stem.isdigit():
            players.append(f.stem)
    return sorted(players, key=lambda x: int(x))


def parse_player_csv(match: str, player: str) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    csv_path = GAME_ROOT / match / f"{player}.csv"
    if not csv_path.exists():
        raise FileNotFoundError(str(csv_path))

    with csv_path.open("r", encoding="cp1252", newline="") as f:
        rows = list(csv.reader(f, delimiter=","))

    if len(rows) < 7:
        raise ValueError(f"CSV too short: {csv_path}")

    corners = []
    for r in rows[1:5]:
        if len(r) >= 2 and r[0] and r[1]:
            corners.append((float(r[0]), float(r[1])))

    if len(corners) < 2:
        raise ValueError(f"Cannot read pitch corners in {csv_path}")

    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]

    pitch = {
        "x_min": min(xs),
        "x_max": max(xs),
        "y_min": min(ys),
        "y_max": max(ys),
        "length": max(xs) - min(xs),
        "width": max(ys) - min(ys),
    }

    header = [h.strip() for h in rows[5]]
    header_l = [h.lower() for h in header]

    ix = header_l.index("xpos[m]")
    iy = header_l.index("ypos[m]")
    it = header_l.index("time[iso-utc]")

    positions = []
    for r in rows[6:]:
        try:
            positions.append({"x": float(r[ix]), "y": float(r[iy]), "t": r[it]})
        except Exception:
            continue

    return pitch, positions


def parse_iso_utc(ts: str) -> Optional[datetime]:
    try:
        return datetime.strptime(ts.strip(), "%Y%m%dT%H%M%S%f")
    except Exception:
        return None


def _minute_label(base: int, extra: int) -> str:
    return f"{base}+{extra}" if extra > 0 else str(base)


def estimate_halves_and_added_time(match: str) -> Dict[str, Any]:
    players = list_players(match)
    if not players:
        raise ValueError(f"no players found for match {match}")

    best_player = None
    best_times = None

    for pl in players:
        try:
            _, pos = parse_player_csv(match, pl)
            times = []
            for p in pos:
                dt = parse_iso_utc(p.get("t", ""))
                if dt is not None:
                    times.append(dt)
            times.sort()
            if len(times) < 10:
                continue
            if best_times is None or len(times) > len(best_times):
                best_times = times
                best_player = pl
        except Exception:
            continue

    if not best_times or not best_player:
        raise ValueError("not enough timestamps to estimate halves")

    times = best_times

    gaps = []
    for i in range(1, len(times)):
        d = (times[i] - times[i-1]).total_seconds()
        gaps.append((d, i))

    if not gaps:
        raise ValueError("no gaps found")

    max_gap_s, idx = max(gaps, key=lambda x: x[0])

    t_start = times[0]
    t_end = times[-1]
    t_before_gap = times[idx - 1]
    t_after_gap = times[idx]

    dur1_s = (t_before_gap - t_start).total_seconds()
    dur2_s = (t_end - t_after_gap).total_seconds()

    dur1_min = dur1_s / 60.0
    dur2_min = dur2_s / 60.0

    half1_est = int(round(dur1_min))
    half2_est = int(round(dur2_min))

    add1 = max(0, half1_est - 45)
    add2 = max(0, half2_est - 45)

    half1_end_label = _minute_label(45, add1)
    half2_end_label = _minute_label(90, add2)

    return {
        "match": match,
        "sample_player": best_player,
        "half_time_gap_seconds": round(max_gap_s, 1),
        "half_time_gap_minutes": round(max_gap_s / 60.0, 2),
        "half1_minutes_est": round(dur1_min, 2),
        "half2_minutes_est": round(dur2_min, 2),
        "added_time_half1": add1,
        "added_time_half2": add2,
        "half1_end_label": half1_end_label,
        "half2_end_label": half2_end_label,
        "minute_max_label": half2_end_label,
    }


def split_halves(positions):
    pts = [(parse_iso_utc(p["t"]), p["x"], p["y"]) for p in positions]
    pts.sort(key=lambda a: (a[0] is None, a[0]))
    mid = len(pts) // 2
    return (
        [{"x": x, "y": y} for _, x, y in pts[:mid]],
        [{"x": x, "y": y} for _, x, y in pts[mid:]]
    )


def flip_points(pitch, pts):
    x0, x1 = pitch["x_min"], pitch["x_max"]
    y0, y1 = pitch["y_min"], pitch["y_max"]
    return [{"x": x1 - (p["x"] - x0), "y": y1 - (p["y"] - y0)} for p in pts]

# ===================== STATS + CACHE =====================

def cache_path_stats(match, player, smooth_s=SPEED_SMOOTH_S, cap_ms=MAX_SPEED_MS):
    return CACHE_DIR / f"{match}__{player}__stats__smooth{int(smooth_s*1000)}ms__cap{cap_ms:.1f}.json"


def cache_path_dist(match, player, smooth_s=SPEED_SMOOTH_S, cap_ms=MAX_SPEED_MS):
    return CACHE_DIR / f"{match}__{player}__dist__smooth{int(smooth_s*1000)}ms__cap{cap_ms:.1f}.json"


def compute_player_stats(positions):
    series = []
    for p in positions:
        dt = parse_iso_utc(p["t"])
        if dt is None:
            continue
        series.append((dt, p["x"], p["y"]))
    series.sort(key=lambda a: a[0])

    if len(series) < 2:
        return {
            "max_speed_kmh": None,
            "avg_speed_moving_kmh": None,
            "total_distance_km": 0.0,
            "high_speed_distance_km": 0.0,
            "high_speed_time_s": 0.0,
            "sprint_count": 0,
            "strong_accel_count": 0,
            "strong_decel_count": 0,
            "filtered_segments": 0,
            "speed_cap_ms": MAX_SPEED_MS,
            "speed_smooth_s": SPEED_SMOOTH_S
        }

    total_dist = 0.0
    moving_dist = 0.0
    moving_time = 0.0
    high_dist = 0.0
    high_time = 0.0
    filtered = 0

    seg_speeds = []
    seg_dts = []

    for i in range(1, len(series)):
        t1, x1, y1 = series[i - 1]
        t2, x2, y2 = series[i]
        dt = (t2 - t1).total_seconds()
        if dt <= 0:
            continue
        dist = math.hypot(x2 - x1, y2 - y1)
        v = dist / dt
        if v > MAX_SPEED_MS:
            filtered += 1
            continue

        seg_dts.append(dt)
        seg_speeds.append(v)

        total_dist += dist
        if v >= MOVING_SPEED_MS:
            moving_dist += dist
            moving_time += dt
        if v >= HIGH_SPEED_MS:
            high_dist += dist
            high_time += dt

    avg_speed_moving = (moving_dist / moving_time) if moving_time > 0 else None

    window_speeds = []
    j = 0
    n = len(series)
    for i in range(n):
        ti, xi, yi = series[i]
        if j < i + 1:
            j = i + 1
        while j < n and (series[j][0] - ti).total_seconds() < SPEED_SMOOTH_S:
            j += 1
        if j >= n:
            break
        tj, xj, yj = series[j]
        dtw = (tj - ti).total_seconds()
        if dtw <= 0:
            continue
        distw = math.hypot(xj - xi, yj - yi)
        vw = distw / dtw
        if vw > MAX_SPEED_MS:
            continue
        window_speeds.append(vw)

    max_speed = max(window_speeds) if window_speeds else None

    sprint_count = 0
    last_v = None
    strong_accel = 0
    strong_decel = 0
    for v, dt in zip(seg_speeds, seg_dts):
        if last_v is not None and last_v < SPRINT_SPEED_MS and v >= SPRINT_SPEED_MS:
            sprint_count += 1
        if last_v is not None and dt > 0:
            a = (v - last_v) / dt
            if a >= STRONG_ACCEL_MS2:
                strong_accel += 1
            elif a <= STRONG_DECEL_MS2:
                strong_decel += 1
        last_v = v

    return {
        "max_speed_kmh": round(max_speed * 3.6, 2) if max_speed is not None else None,
        "avg_speed_moving_kmh": round(avg_speed_moving * 3.6, 2) if avg_speed_moving is not None else None,
        "total_distance_km": round(total_dist / 1000, 3),
        "high_speed_distance_km": round(high_dist / 1000, 3),
        "high_speed_time_s": round(high_time, 1),
        "sprint_count": int(sprint_count),
        "strong_accel_count": int(strong_accel),
        "strong_decel_count": int(strong_decel),
        "filtered_segments": int(filtered),
        "speed_cap_ms": MAX_SPEED_MS,
        "speed_smooth_s": SPEED_SMOOTH_S
    }


def get_player_stats_cached(match, player):
    cp = cache_path_stats(match, player)
    if cp.exists():
        return json.loads(cp.read_text(encoding="utf-8"))

    _, positions = parse_player_csv(match, player)
    stats = compute_player_stats(positions)
    payload = {"kind": "player_stats", "match": match, "player": player, "stats": stats}
    cp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def compute_speed_distribution(match: str, player: str) -> Dict[str, Any]:
    _, positions = parse_player_csv(match, player)

    series = []
    for p in positions:
        dt = parse_iso_utc(p["t"])
        if dt is None:
            continue
        series.append((dt, p["x"], p["y"]))
    series.sort(key=lambda a: a[0])

    if len(series) < 2:
        return {"labels": [], "seconds": [], "percent": []}

    seg_dt = []
    seg_speed = []

    for i in range(1, len(series)):
        t1, x1, y1 = series[i - 1]
        t2, x2, y2 = series[i]
        dt = (t2 - t1).total_seconds()
        if dt <= 0:
            continue

        dist = math.hypot(x2 - x1, y2 - y1)
        v = dist / dt

        if v > MAX_SPEED_MS:
            continue

        seg_dt.append(dt)
        seg_speed.append(v)

    if not seg_speed:
        return {"labels": [], "seconds": [], "percent": []}

    vmax = max(seg_speed)
    if vmax <= 0:
        return {"labels": [], "seconds": [], "percent": []}

    edges = [0, 0.2, 0.4, 0.6, 0.8, 0.95, 1.01]
    labels = ["0–20% Vmax", "20–40%", "40–60%", "60–80%", "80–95%", "95–100%"]

    seconds = [0.0 for _ in range(len(labels))]

    for v, dt in zip(seg_speed, seg_dt):
        v_pct = v / vmax
        idx = bisect_right(edges, v_pct) - 1
        if 0 <= idx < len(seconds):
            seconds[idx] += dt

    total = sum(seconds)
    percent = [(s / total * 100.0) if total > 0 else 0.0 for s in seconds]

    return {
        "labels": labels,
        "seconds": [round(s, 2) for s in seconds],
        "percent": [round(p, 2) for p in percent],
        "total_seconds": round(total, 2),
        "vmax_kmh": round(vmax * 3.6, 2),
        "mode": "percent_vmax"
    }


def get_speed_distribution_cached(match, player):
    cp = cache_path_dist(match, player)
    if cp.exists():
        return json.loads(cp.read_text(encoding="utf-8"))

    dist = compute_speed_distribution(match, player)
    payload = {"kind": "speed_distribution", "match": match, "player": player, "distribution": dist}
    cp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload

# =================== POSTE depuis PDF (page 3) ===================

def find_overall_pdf(match: str) -> Optional[Path]:
    match_dir = GAME_ROOT / match
    if not match_dir.exists():
        return None

    pdfs = list(match_dir.glob("*.pdf"))
    if not pdfs:
        return None

    keywords = ["overall", "report", "summary", "team", "match"]
    for kw in keywords:
        for p in pdfs:
            if kw in p.name.lower():
                return p

    pdfs.sort(key=lambda p: p.stat().st_size, reverse=True)
    return pdfs[0]


def format_name_nom_p(name_raw: str) -> str:
    s = (name_raw or "").strip().replace("...", "").strip()
    parts = [p for p in re.split(r"\s+", s) if p]
    if not parts:
        return ""
    last = parts[0].upper()
    first_initial = parts[1][0].upper() + "." if len(parts) >= 2 and parts[1] else ""
    return (last + (" " + first_initial if first_initial else "")).strip()


def extract_players_from_pdf(pdf_path: Path) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}

    with pdfplumber.open(str(pdf_path)) as pdf:
        if len(pdf.pages) < 3:
            return {}
        page = pdf.pages[2]
        text = page.extract_text() or ""
        if not text.strip():
            return {}

    lines = [l.strip() for l in text.splitlines() if l.strip()]

    time_re = re.compile(r"\b\d{2}:\d{2}:\d{2}\b")
    sensor_re = re.compile(r"^\d{2}\b")

    positions = [
        "goalkeeper",
        "center back", "left back", "right back",
        "center midfield", "left midfield", "right midfield",
        "center forward", "left forward", "right forward",
    ]

    for l in lines:
        if not sensor_re.search(l):
            continue
        if not time_re.search(l):
            continue

        low = l.lower()

        pos_found = None
        for pos in sorted(positions, key=len, reverse=True):
            if pos in low:
                pos_found = pos
                break
        if not pos_found:
            continue

        m = re.match(r"^(\d{2})\b", l)
        if not m:
            continue
        sensor = m.group(1)

        tmp = re.sub(r"^\d{2}\s+\d+\s+", "", l).strip()
        low_tmp = tmp.lower()
        idx = low_tmp.find(pos_found)
        name_part = tmp[:idx].strip() if idx >= 0 else ""

        name_parts = [p for p in re.split(r"\s+", name_part.replace("...", "")) if p]
        name_raw = " ".join(name_parts[:2])
        name_fmt = format_name_nom_p(name_raw)

        out[sensor] = {"position": pos_found, "name": name_fmt}

    return out


def players_cache_path(match: str) -> Path:
    return CACHE_POS_DIR / f"{match}__players.json"


def get_players_for_match(match: str) -> Dict[str, Dict[str, str]]:
    """
    IMPORTANT: renvoie TOUJOURS des noms anonymisés.
    Si un cache existant contient des vrais noms, on réécrit le cache avec les noms anonymisés.
    """
    cp = players_cache_path(match)

    if cp.exists():
        try:
            raw = json.loads(cp.read_text(encoding="utf-8"))
            anon = _anonymize_players_mapping(raw)
            # si le cache n'était pas anonymisé, on le met à jour
            if raw and isinstance(raw, dict):
                any_real = any((info or {}).get("name") and (info or {}).get("name") != anon.get(str(s), {}).get("name")
                               for s, info in raw.items())
                if any_real:
                    cp.write_text(json.dumps(anon, ensure_ascii=False), encoding="utf-8")
            return anon
        except Exception:
            pass

    pdf_path = find_overall_pdf(match)
    if not pdf_path:
        cp.write_text(json.dumps({}, ensure_ascii=False), encoding="utf-8")
        return {}

    mapping = extract_players_from_pdf(pdf_path)
    mapping = _anonymize_players_mapping(mapping)
    cp.write_text(json.dumps(mapping, ensure_ascii=False), encoding="utf-8")
    return mapping


def build_poste_index(force: bool = False) -> Dict[str, Any]:
    if POSTE_INDEX_PATH.exists() and not force:
        return json.loads(POSTE_INDEX_PATH.read_text(encoding="utf-8"))

    if POSTE_INDEX_LOCK.exists() and not force:
        if POSTE_INDEX_PATH.exists():
            return json.loads(POSTE_INDEX_PATH.read_text(encoding="utf-8"))
        return {"status": "building", "postes": [], "poste_to_players": {}}

    POSTE_INDEX_LOCK.write_text("building", encoding="utf-8")

    poste_to_players: Dict[str, Dict[str, Dict[str, Any]]] = {}
    postes_set = set()

    try:
        for match in list_matches():
            mp = get_players_for_match(match)  # déjà anonymisé
            if not mp:
                continue

            for sensor, info in mp.items():
                pos = (info.get("position") or "").strip().lower()
                name = (info.get("name") or "").strip()
                if not pos:
                    continue

                postes_set.add(pos)

                entry = poste_to_players.setdefault(pos, {}).setdefault(sensor, {
                    "sensor": sensor,
                    "name": name,
                    "matches": []
                })
                entry["matches"].append(match)

        for pos, sensors in poste_to_players.items():
            for sensor, entry in sensors.items():
                entry["matches"] = sorted(set(entry["matches"]))

        payload = {
            "status": "ok",
            "postes": sorted(postes_set),
            "poste_to_players": poste_to_players
        }
        POSTE_INDEX_PATH.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return payload

    finally:
        try:
            POSTE_INDEX_LOCK.unlink()
        except Exception:
            pass


def get_poste_index() -> Dict[str, Any]:
    if POSTE_INDEX_PATH.exists():
        return json.loads(POSTE_INDEX_PATH.read_text(encoding="utf-8"))
    return build_poste_index(force=False)

# ===================== GOALS (manual file) =====================

def ensure_goals_cache() -> List[Dict[str, Any]]:
    global GOALS_CACHE
    if GOALS_CACHE is not None:
        return GOALS_CACHE

    if not GOALS_CSV_PATH.exists():
        GOALS_CACHE = []
        return GOALS_CACHE

    out: List[Dict[str, Any]] = []
    with GOALS_CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        sample = f.read(2048)
        f.seek(0)
        delim = ";" if sample.count(";") >= sample.count(",") else ","
        reader = csv.DictReader(f, delimiter=delim)
        for row in reader:
            out.append(row)

    GOALS_CACHE = out
    return GOALS_CACHE


def _date_to_folder_date(s: str) -> str:
    if not s:
        return ""
    s = str(s).strip()
    s = s.replace("-", "/").replace("_", "/")
    parts = [p.strip() for p in s.split("/") if p.strip()]
    if len(parts) == 3:
        dd, mm, yyyy = parts[0].zfill(2), parts[1].zfill(2), parts[2]
        return f"{dd}_{mm}_{yyyy}"
    return s.replace("/", "_")


def normalize_minute(m: str) -> Optional[int]:
    if not m:
        return None
    s = str(m).strip()
    if not s:
        return None
    s = s.replace("’", "").replace("'", "").strip()
    if "+" in s:
        a, b = s.split("+", 1)
        try:
            return int(a) + int(b)
        except Exception:
            return None
    try:
        return int(s)
    except Exception:
        return None

# ===================== TRACKING (Moments/Buts) + CACHE =====================

def cache_path_tracking(match: str, dt_ms: int) -> Path:
    return CACHE_TRACK_DIR / f"{match}__dt{dt_ms}.json"


def compute_match_tracking(match: str, dt_ms: int) -> Dict[str, Any]:
    players = list_players(match)
    if not players:
        raise ValueError(f"no players found for match {match}")

    pitch, _ = parse_player_csv(match, players[0])

    def to_series(positions):
        s = []
        for p in positions:
            dt = parse_iso_utc(p.get("t", ""))
            if dt is None:
                continue
            s.append((dt, p["x"], p["y"]))
        s.sort(key=lambda a: a[0])
        return s

    series_by_player = {}
    best_series = None

    for pl in players:
        try:
            _, pos = parse_player_csv(match, pl)
            s = to_series(pos)
            if len(s) >= 2:
                series_by_player[pl] = s
                if best_series is None or len(s) > len(best_series):
                    best_series = s
        except Exception:
            continue

    if not series_by_player or not best_series:
        raise ValueError("no valid tracking data")

    gaps = []
    for i in range(1, len(best_series)):
        d = (best_series[i][0] - best_series[i-1][0]).total_seconds()
        gaps.append((d, i))

    max_gap_s, idx = max(gaps, key=lambda x: x[0])

    if max_gap_s < 120:
        first_half_end = best_series[len(best_series)//2][0]
        second_half_start = first_half_end
    else:
        first_half_end = best_series[idx-1][0]
        second_half_start = best_series[idx][0]

    t_start = best_series[0][0]
    t_end = best_series[-1][0]

    first_half_seconds = (first_half_end - t_start).total_seconds()
    second_half_seconds = (t_end - second_half_start).total_seconds()

    first_half_minutes = first_half_seconds / 60.0
    second_half_minutes = second_half_seconds / 60.0

    added1 = max(0, int(round(first_half_minutes)) - 45)
    added2 = max(0, int(round(second_half_minutes)) - 45)

    total_real_seconds = first_half_seconds + second_half_seconds
    step_s = max(0.05, min(2.0, dt_ms / 1000.0))
    n = int(total_real_seconds // step_s) + 1

    timeline = [round(i * step_s, 3) for i in range(n)]

    out_players = {}

    for pl, s in series_by_player.items():
        xs = [None] * n
        ys = [None] * n

        j = 0
        last_x = None
        last_y = None

        for i in range(n):
            real_seconds = timeline[i]

            if real_seconds <= first_half_seconds:
                target_dt = t_start + timedelta(seconds=real_seconds)
            else:
                target_dt = second_half_start + timedelta(seconds=(real_seconds - first_half_seconds))

            while j < len(s) and s[j][0] <= target_dt:
                last_x = s[j][1]
                last_y = s[j][2]
                j += 1

            xs[i] = last_x
            ys[i] = last_y

        out_players[pl] = {"x": xs, "y": ys}

    return {
        "pitch": pitch,
        "timeline": timeline,
        "players": out_players,
        "time_info": {
            "first_half_seconds": round(first_half_seconds, 2),
            "first_half_minutes": round(first_half_minutes, 2),
            "second_half_minutes": round(second_half_minutes, 2),
            "added_time_half1": int(added1),
            "added_time_half2": int(added2),
            "half_time_gap_seconds": round(max_gap_s, 1),
            "total_seconds": round(total_real_seconds, 2)
        }
    }

# ===================== PAGES =====================

@app.get("/")
def page_main():
    return send_from_directory("static", "main.html")


@app.get("/joueur")
def page_joueur():
    return send_from_directory("static", "joueur.html")


@app.get("/poste")
def page_poste():
    return send_from_directory("static", "poste.html")


@app.get("/moments")
def page_moments():
    return send_from_directory("static", "moments.html")


@app.get("/static/<path:path>")
def static_files(path):
    return send_from_directory("static", path)

# ===================== APIs =====================

@app.get("/api/matches")
def api_matches():
    return jsonify({"matches": list_matches()})


@app.get("/api/players")
def api_players():
    """
    Renvoie la liste des joueurs d'un match avec noms anonymisés stables:
      {"players":[{"sensor":"04","name":"MARTIN A."}, ...]}
    """
    match = request.args.get("match", "").strip()
    if not match:
        return jsonify({"players": []})

    sensors = list_players(match)  # ["04","05",...]
    pdf_map = get_players_for_match(match)  # déjà anonymisé

    players = []
    for s in sensors:
        s2 = str(s).zfill(2) if str(s).isdigit() else str(s)
        name = pdf_map.get(s2, {}).get("name") or anonymized_name_for_sensor(s2)
        players.append({"sensor": s2, "name": name})

    players.sort(key=lambda x: x["name"])
    return jsonify({"players": players})


@app.get("/api/points_halves")
def api_points_halves():
    match = request.args.get("match", "")
    player = request.args.get("player", "")
    flip = request.args.get("flip", "0")

    if not match or not player:
        return jsonify({"error": "missing match/player"}), 400

    try:
        pitch, positions = parse_player_csv(match, player)
        first, second = split_halves(positions)
        if flip == "1":
            second = flip_points(pitch, second)

        return jsonify({
            "pitch": pitch,
            "first": {"x": [p["x"] for p in first], "y": [p["y"] for p in first]},
            "second": {"x": [p["x"] for p in second], "y": [p["y"] for p in second]},
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.get("/api/player_stats")
def api_player_stats():
    match = request.args.get("match", "")
    player = request.args.get("player", "")
    if not match or not player:
        return jsonify({"error": "missing match/player"}), 400
    try:
        return jsonify(get_player_stats_cached(match, player))
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.get("/api/speed_distribution")
def api_speed_distribution():
    match = request.args.get("match", "")
    player = request.args.get("player", "")
    if not match or not player:
        return jsonify({"error": "missing match/player"}), 400
    try:
        return jsonify(get_speed_distribution_cached(match, player))
    except Exception as e:
        return jsonify({"error": str(e)}), 400

# --------- POSTE ---------

METRICS = ["total_distance_km", "max_speed_kmh", "high_speed_distance_km", "sprint_count"]


@app.get("/api/postes")
def api_postes():
    idx = get_poste_index()
    return jsonify({"postes": idx.get("postes", []), "status": idx.get("status", "ok")})


@app.get("/api/poste_occurrences")
def api_poste_occurrences():
    poste = request.args.get("poste", "").strip().lower()
    if not poste:
        return jsonify({"error": "missing poste"}), 400

    idx = get_poste_index()
    p2p = idx.get("poste_to_players", {})

    if poste not in p2p:
        return jsonify({"poste": poste, "players": []})

    players = list(p2p[poste].values())
    for p in players:
        # sécurité: si un vieux cache contenait un vrai nom, on force l'anonymisation
        s = str(p.get("sensor", "")).zfill(2) if str(p.get("sensor", "")).isdigit() else str(p.get("sensor", ""))
        p["name"] = anonymized_name_for_sensor(s)
        p["count"] = len(p.get("matches", []))

    players.sort(key=lambda x: (-(x["count"]), int(x["sensor"]) if str(x["sensor"]).isdigit() else 999999))
    return jsonify({"poste": poste, "players": players})


@app.get("/api/poste_compare")
def api_poste_compare():
    poste = request.args.get("poste", "").strip().lower()
    if not poste:
        return jsonify({"error": "missing poste"}), 400

    idx = get_poste_index()
    p2p = idx.get("poste_to_players", {})

    if poste not in p2p:
        return jsonify({"poste": poste, "poste_avg": {}, "players": [], "metrics": METRICS})

    players_map = p2p[poste]

    players_out = []
    all_stats = []

    for sensor, info in players_map.items():
        matches = info.get("matches", [])
        if not matches:
            continue

        stats_list = []
        for m in matches:
            try:
                payload = get_player_stats_cached(m, sensor)
                s = payload.get("stats", {})
                if s:
                    stats_list.append(s)
                    all_stats.append(s)
            except Exception:
                continue

        if not stats_list:
            continue

        avg = {}
        for k in METRICS:
            vals = [x.get(k) for x in stats_list if x.get(k) is not None]
            avg[k] = (sum(vals) / len(vals)) if vals else None

        s2 = str(sensor).zfill(2) if str(sensor).isdigit() else str(sensor)
        players_out.append({
            "sensor": s2,
            "name": anonymized_name_for_sensor(s2),
            "matches": matches,
            "count": len(matches),
            "avg": avg
        })

    poste_avg = {}
    for k in METRICS:
        vals = [x.get(k) for x in all_stats if x.get(k) is not None]
        poste_avg[k] = (sum(vals) / len(vals)) if vals else None

    for p in players_out:
        delta = {}
        for k in METRICS:
            a = p["avg"].get(k)
            b = poste_avg.get(k)
            delta[k] = (a - b) if (a is not None and b is not None) else None
        p["delta_vs_poste"] = delta

    players_out.sort(key=lambda x: (x["avg"].get("total_distance_km") is None,
                                   -(x["avg"].get("total_distance_km") or 0)))

    return jsonify({
        "poste": poste,
        "poste_avg": poste_avg,
        "players": players_out,
        "metrics": METRICS
    })


@app.get("/api/build_poste_index")
def api_build_poste_index():
    force = request.args.get("force", "0") == "1"
    payload = build_poste_index(force=force)
    return jsonify(payload)

# --------- TRACKING ---------

@app.get("/api/match_tracking")
def api_match_tracking():
    match = request.args.get("match", "").strip()
    if not match:
        return jsonify({"error": "missing match"}), 400

    dt_ms_raw = request.args.get("dt_ms", "200")
    try:
        dt_ms = int(dt_ms_raw)
        dt_ms = max(50, min(dt_ms, 2000))
    except Exception:
        dt_ms = 200

    cp = cache_path_tracking(match, dt_ms)
    if cp.exists():
        try:
            return jsonify(json.loads(cp.read_text(encoding="utf-8")))
        except Exception:
            try:
                cp.unlink()
            except Exception:
                pass

    try:
        payload = compute_match_tracking(match, dt_ms)
        cp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return jsonify(payload)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.get("/api/match_time_info")
def api_match_time_info():
    match = request.args.get("match", "").strip()
    if not match:
        return jsonify({"error": "missing match"}), 400

    players = list_players(match)
    if not players:
        return jsonify({"error": "no players"}), 400

    best = None
    best_len = 0
    for pl in players:
        try:
            _, pos = parse_player_csv(match, pl)
            series = []
            for p in pos:
                dt = parse_iso_utc(p.get("t", ""))
                if dt is not None:
                    series.append(dt)
            series.sort()
            if len(series) > best_len:
                best_len = len(series)
                best = series
        except Exception:
            continue

    if not best or len(best) < 10:
        return jsonify({"added_time_half1": 0, "added_time_half2": 0, "half_break_seconds": 0})

    gaps = []
    for i in range(1, len(best)):
        gaps.append(((best[i] - best[i-1]).total_seconds(), i))
    gap_s, idx = max(gaps, key=lambda x: x[0])

    if gap_s < 120:
        return jsonify({"added_time_half1": 0, "added_time_half2": 0, "half_break_seconds": 0})

    t_start = best[0]
    t_end = best[-1]
    t_break_start = best[idx-1]
    t_break_end = best[idx]

    first_half_played = (t_break_start - t_start).total_seconds()
    second_half_played = (t_end - t_break_end).total_seconds()

    first_min = int(round(first_half_played / 60.0))
    second_min = int(round(second_half_played / 60.0))

    added1 = max(0, first_min - 45)
    added2 = max(0, (45 + second_min) - 90)

    return jsonify({
        "added_time_half1": int(added1),
        "added_time_half2": int(added2),
        "half_break_seconds": int(round(gap_s)),
        "first_half_minutes": int(first_min),
        "second_half_minutes": int(second_min),
    })


# --------- BUILD TRACKING CACHE ONLY ---------

@app.get("/api/build_tracking_cache")
def api_build_tracking_cache():
    """
    Pré-calcule le cache_tracking pour TOUS les matchs.
    ⚠️ Peut durer longtemps si beaucoup de matchs.
    """

    report = {
        "matches_total": 0,
        "tracking_built": 0,
        "tracking_skipped_cached": 0,
        "errors": 0,
        "status": "running"
    }

    dt_ms = 200  # même valeur que ton front utilise

    matches = list_matches()
    report["matches_total"] = len(matches)

    for match in matches:
        cp = cache_path_tracking(match, dt_ms)

        if cp.exists():
            report["tracking_skipped_cached"] += 1
            continue

        try:
            payload = compute_match_tracking(match, dt_ms)
            cp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            report["tracking_built"] += 1
        except Exception:
            report["errors"] += 1
            continue

    report["status"] = "done"
    return jsonify(report)



# --------- GOALS (manual) ---------

@app.get("/api/match_goals")
def api_match_goals():
    """
    Renvoie les buts de l'EQUIPE d'après le fichier manuel:
      Date;Scorer;Minute

    Output:
      { match, goals:[{minute, scorer}], count, message }
    """
    match = request.args.get("match", "").strip()  # ex: "04_08_2019"
    if not match:
        return jsonify({"error": "missing match"}), 400

    rows = ensure_goals_cache()

    # ✅ mapping "réel" (PDF) -> sensor, puis sensor -> pseudo
    real_map = get_real_players_for_match(match)  # { "04": {"name":"ALVES L.", ...}, ... }
    real_name_to_sensor: Dict[str, str] = {}
    for sensor, info in (real_map or {}).items():
        n = (info or {}).get("name", "")
        if n:
            real_name_to_sensor[_norm_name_key(n)] = str(sensor).zfill(2) if str(sensor).isdigit() else str(sensor)

    goals = []
    for r in rows:
        d = (r.get("Date") or r.get("date") or r.get("Match") or "").strip()
        folder_date = _date_to_folder_date(d)
        if folder_date != match:
            continue

        scorer_raw = (r.get("Scorer") or r.get("scorer") or r.get("Buteur") or "").strip()
        minute = (r.get("Minute") or r.get("minute") or r.get("Min") or "").strip()

        if not scorer_raw or not minute:
            continue

        # ✅ scorer -> pseudo stable
        scorer_key = _norm_name_key(scorer_raw)
        sensor = real_name_to_sensor.get(scorer_key)

        if sensor:
            scorer_display = anonymized_name_for_sensor(sensor)
        else:
            # fallback: pseudo stable basé sur le texte du scorer
            scorer_display = anonymized_name_for_key(scorer_key)

        goals.append({
            "minute": minute,
            "minute_sort": normalize_minute(minute),
            "scorer": scorer_display
        })

    goals.sort(key=lambda g: (g["minute_sort"] is None, g["minute_sort"] or 9999, g["scorer"]))

    message = ""
    if not goals:
        message = "Pas de buts pour VOTRE EQUIPE lors de ce match ou données manquantes"

    return jsonify({
        "match": match,
        "goals": [{"minute": g["minute"], "scorer": g["scorer"]} for g in goals],
        "count": len(goals),
        "message": message
    })


# --------- BUILD ALL CACHE (nuit) ---------

@app.get("/api/build_all_cache")
def api_build_all_cache():
    report = {
        "matches_processed": 0,
        "players_processed": 0,
        "tracking_built": 0,
        "tracking_skipped_cached": 0,
        "status": "running"
    }

    for match in list_matches():
        players = list_players(match)
        report["matches_processed"] += 1

        for player in players:
            try:
                get_player_stats_cached(match, player)
                get_speed_distribution_cached(match, player)
                report["players_processed"] += 1
            except Exception:
                continue

    build_poste_index(force=True)

    dt_ms = 200
    for match in list_matches():
        cp = cache_path_tracking(match, dt_ms)
        if cp.exists():
            report["tracking_skipped_cached"] += 1
            continue
        try:
            payload = compute_match_tracking(match, dt_ms)
            cp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            report["tracking_built"] += 1
        except Exception:
            continue

    report["status"] = "done"
    return jsonify(report)

# ===================== RUN =====================

if __name__ == "__main__":
    # charge la map dès le démarrage (optionnel mais pratique)
    _load_anon_map()
    app.run(debug=True)
