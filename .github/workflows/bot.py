"""Agrega a Spotify los temas de Aspen 102.3 que sonaron en tu horario."""
import base64, json, os, re, sys, time, unicodedata
import urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

RADIO = "https://np.tritondigital.com/public/nowplaying?mountName=ASPEN&eventType=track&numberToFetch=50"
BA = timezone(timedelta(hours=-3))
DIAS = ["lu", "ma", "mi", "ju", "vi", "sa", "do"]
LOOKBACK = 2 * 3600  # segundos hacia atrás que revisa en cada ejecución
token = None


def http(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "bot-radio", **(headers or {})})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            wait = int(e.headers.get("Retry-After") or 10)
            if e.code == 429 and attempt == 1 and wait <= 60:
                time.sleep(wait)
                continue
            sys.exit(f"Error {e.code}: {e.read().decode(errors='replace')[:200]}")


def login():
    global token
    basic = base64.b64encode(f"{os.environ['SPOTIFY_CLIENT_ID']}:{os.environ['SPOTIFY_CLIENT_SECRET']}".encode()).decode()
    body = urllib.parse.urlencode({"grant_type": "refresh_token",
                                   "refresh_token": os.environ["SPOTIFY_REFRESH_TOKEN"]}).encode()
    token = json.loads(http("https://accounts.spotify.com/api/token", body,
                            {"Authorization": "Basic " + basic}))["access_token"]


def api(path, body=None):
    url = path if path.startswith("http") else "https://api.spotify.com/v1" + path
    data = None if body is None else json.dumps(body).encode()
    return json.loads(http(url, data, {"Authorization": "Bearer " + token, "Content-Type": "application/json"}))


def parse_radio(xml):
    songs = []
    for n in ET.fromstring(xml).iter("nowplaying-info"):
        p = {e.get("name"): (e.text or "").strip() for e in n.iter("property")}
        start = int(p.get("cue_time_start") or 0) / 1000 or int(n.get("timestamp") or 0)
        if p.get("cue_title") and p.get("track_artist_name") and start:
            songs.append({"title": p["cue_title"], "artist": p["track_artist_name"], "time": start})
    songs.sort(key=lambda s: s["time"])
    return [s for i, s in enumerate(songs) if not i or (s["title"], s["artist"]) !=
            (songs[i - 1]["title"], songs[i - 1]["artist"]) or s["time"] - songs[i - 1]["time"] > 600]


def in_schedule(ts, hours, days):
    """hours: '08:00-10:00' (puede cruzar medianoche). days: 'lu,ma' o vacío = todos."""
    start, end = [int(h) * 60 + int(m) for h, m in (x.split(":") for x in hours.replace(" ", "").split("-"))]
    d = datetime.fromtimestamp(ts, BA)
    minute, day = d.hour * 60 + d.minute, d.weekday()
    if start < end:
        inside = start <= minute < end
    else:
        inside = minute >= start or minute < end
        if minute < end:
            day = (day - 1) % 7  # pertenece al día en que empezó
    wanted = [x.strip().lower().replace("á", "a") for x in days.split(",") if x.strip()]
    unknown = [x for x in wanted if x not in DIAS]
    if unknown:
        sys.exit(f"DIAS no válidos: {unknown}. Usá: {','.join(DIAS)}")
    return inside and (not wanted or DIAS[day] in wanted)


def program_of(ts):
    d = datetime.fromtimestamp(ts, BA)
    day, h = (d.weekday() + 1) % 7, d.hour  # 0 = domingo
    if (day == 6 and h >= 23) or (day == 0 and h < 4):
        return "Aspen Club"
    if h < 1:
        if 2 <= day <= 5:
            return "Aspen Night"
        if day in (0, 1):
            return "Aspen Weekend"
    if day in (0, 6):
        return "Aspen Weekend" if h >= 7 else "Otros horarios"
    for a, b, name in [(6, 10, "Aspen Express"), (10, 13, "Conexión Aspen"),
                       (13, 19, "Mundo Aspen"), (19, 21, "Regreso Aspen")]:
        if a <= h < b:
            return name
    if day <= 4 and h >= 21:
        return "Aspen Night"
    return "Aspen Mix" if day == 5 and h >= 23 else "Otros horarios"


def norm(s):
    s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)|\[.*?\]| - .*$|\bthe\b", "", s))


def overlap(a, b):
    return bool(a and b) and (a in b or b in a)


def find_track(song):
    for q in (f"track:{song['title']} artist:{song['artist']}", f"{song['artist']} {song['title']}"):
        found = api("/search?" + urllib.parse.urlencode({"q": q, "type": "track", "limit": 10}))
        for t in found["tracks"]["items"]:
            if overlap(norm(t["name"]), norm(song["title"])) and any(
                    overlap(norm(a["name"]), norm(song["artist"])) for a in t["artists"]):
                return t["uri"]


def my_playlists():
    result, url = {}, "/me/playlists?limit=50"
    while url:
        page = api(url)
        result.update({p["name"]: p["id"] for p in page["items"] if p})
        url = page["next"]
    return result


def playlist_uris(pid):
    uris, url = set(), f"/playlists/{pid}/items?limit=50"
    while url:
        page = api(url)
        for entry in page["items"]:
            t = entry.get("item") or entry.get("track")
            if t:
                uris.add(t["uri"])
        url = page["next"]
    return uris


def main():
    playlist = os.environ.get("PLAYLIST", "").strip()
    hours = os.environ.get("HORARIO", "").strip()
    if hours.lower() == "no":
        hours = ""
    since, until = (int(os.environ.get(k) or 0) for k in ("DESDE", "HASTA"))
    if not playlist:
        sys.exit("Falta la variable PLAYLIST.")
    now = time.time()
    if not hours and now > until + LOOKBACK:
        print("No hay nada programado.")
        return
    xml = http(f"{RADIO}&_={int(time.time())}")
    songs = parse_radio(xml)
    if not songs:
        sys.exit("La radio no devolvió temas.")
    days = os.environ.get("DIAS", "")
    days = "" if days.lower() == "todos" else days
    todo = [s for s in songs if now - s["time"] <= LOOKBACK
            and (since <= s["time"] < until or (hours and in_schedule(s["time"], hours, days)))]
    print(f"Radio: {len(songs)} temas. En tu horario (últimas 2 h): {len(todo)}")
    if not todo:
        return
    login()
    by_program = playlist.lower() == "programas"
    names = my_playlists() if by_program else {}
    match = re.search(r"playlist[/:]([A-Za-z0-9]+)", playlist)
    cache = {}
    for s in todo:
        if by_program:
            name = "Radio - " + program_of(s["time"])
            if name not in names:
                names[name] = api("/me/playlists", {"name": name, "public": False})["id"]
            pid = names[name]
        else:
            pid = match.group(1) if match else playlist
        if pid not in cache:
            cache[pid] = playlist_uris(pid)
        label = f"{s['artist']} - {s['title']}"
        uri = find_track(s)
        if not uri:
            print("No encontrada:", label)
        elif uri not in cache[pid]:
            api(f"/playlists/{pid}/items", {"uris": [uri]})
            cache[pid].add(uri)
            print("Agregada:", label)


if __name__ == "__main__":
    main()
