#!/usr/bin/env python3
"""
weatr.py — alternativa a `curl wttr.in` usando la API gratuita de Open-Meteo.
Arreglado el descuadre de tablas causado por la longitud de caracteres ANSI invisibles.

Uso:
    python weatr.py                  # Santiago, Chile (por defecto)
    python weatr.py "Buenos Aires"
    python weatr.py London
"""

import sys, json, urllib.request, urllib.parse, re
from datetime import datetime, timedelta

DEFAULT_CITY = "Santiago, Chile"

# ── Códigos de Color ANSI ─────────────────────────────────────────────────────
RESET = "\033[0m"
BOLD  = "\033[1m"

# Colores de elementos
YELLOW = "\033[33m"
GRAY   = "\033[90m"
WHITE  = "\033[37m"
BLUE   = "\033[34m"
CYAN   = "\033[36m"

# Colores de temperatura
TEMP_COLD = "\033[36m"   # Cyan para frío (<15°C)
TEMP_MILD = "\033[32m"   # Verde para templado (15°C a 24°C)
TEMP_HOT  = "\033[31m"   # Rojo para calor (>=25°C)

def get_temp_color(temp: float) -> str:
    if temp < 15:
        return TEMP_COLD
    elif temp < 25:
        return TEMP_MILD
    else:
        return TEMP_HOT

def ansi_ljust(text: str, width: int) -> str:
    """Alinea a la izquierda ignorando la longitud de los códigos de color ANSI."""
    # Expresión regular para quitar los códigos ANSI y contar el ancho real impreso
    ansi_escape = re.compile(r'\x1b\[[0-9;]*m')
    plain_len = len(ansi_escape.sub('', text))
    spaces_needed = max(0, width - plain_len)
    return text + (' ' * spaces_needed)

# ── Códigos WMO → (descripción corta, arte ASCII 5 filas con color) ───────────
WMO = {
    0:  ("Clear",        [f"{YELLOW}    \\   /    {RESET}", f"{YELLOW}     .-.     {RESET}", f"{YELLOW}  ― (   ) ―  {RESET}", f"{YELLOW}     `-'     {RESET}", f"{YELLOW}    /   \\    {RESET}"]),
    1:  ("Mainly Clear", [f"{YELLOW}    \\   /    {RESET}", f"{YELLOW}     .-.     {RESET}", f"{YELLOW}  ― (   ) ―  {RESET}", f"{YELLOW}     `-'     {RESET}", f"{YELLOW}    /   \\    {RESET}"]),
    2:  ("Part.Cloudy",  [f"{YELLOW}   \\  /      {RESET}", f"{GRAY} _ /\"\"{YELLOW}.--.{GRAY} . {RESET}", f"{GRAY}   \\_({YELLOW}   {GRAY} ) {RESET}", f"{GRAY}  /(__(__)   {RESET}", "             "]),
    3:  ("Overcast",     ["             ", f"{GRAY}     .--.    {RESET}", f"{GRAY}  .-(    ).  {RESET}", f"{GRAY} (___.__)__) {RESET}", "             "]),
    45: ("Foggy",        ["             ", f"{CYAN} _ - _ - _ - {RESET}", f"{CYAN}  _ - _ - _  {RESET}", f"{CYAN} _ - _ - _ - {RESET}", "             "]),
    48: ("Icy Fog",      ["             ", f"{CYAN} _ - _ - _ - {RESET}", f"{CYAN}  _ - _ - _  {RESET}", f"{CYAN} _ - _ - _ - {RESET}", "             "]),
    51: ("Lt Drizzle",   [f"{GRAY}  .-.        {RESET}", f"{GRAY}   )         {RESET}", f"{GRAY}  (          {RESET}", f"{GRAY}   `-'       {RESET}", f"{BLUE}  / / / /    {RESET}"]),
    53: ("Drizzle",      [f"{GRAY}  .-.        {RESET}", f"{GRAY}   )         {RESET}", f"{GRAY}  (          {RESET}", f"{GRAY}   `-'       {RESET}", f"{BLUE} / / / / /   {RESET}"]),
    55: ("Hvy Drizzle",  [f"{GRAY}  .-.        {RESET}", f"{GRAY}   )         {RESET}", f"{GRAY}  (          {RESET}", f"{GRAY}   `-'       {RESET}", f"{BLUE}/ / / / / /  {RESET}"]),
    61: ("Lt Rain",      [f"{GRAY}  .-.        {RESET}", f"{GRAY}   )         {RESET}", f"{GRAY}  (          {RESET}", f"{GRAY}   `-'       {RESET}", f"{BLUE}  ' ' ' '    {RESET}"]),
    63: ("Rain",         [f"{GRAY}  .-.        {RESET}", f"{GRAY}   )         {RESET}", f"{GRAY}  (          {RESET}", f"{GRAY}   `-'       {RESET}", f"{BLUE} ' ' ' ' '   {RESET}"]),
    65: ("Hvy Rain",     [f"{GRAY}  .-.        {RESET}", f"{GRAY}   )         {RESET}", f"{GRAY}  (          {RESET}", f"{GRAY}   `-'       {RESET}", f"{BLUE}' ' ' ' ' '  {RESET}"]),
    71: ("Lt Snow",      [f"{GRAY}  .-.        {RESET}", f"{GRAY}   )         {RESET}", f"{GRAY}  (          {RESET}", f"{GRAY}   `-'       {RESET}", f"{WHITE}  * * * * {RESET}"]),
    73: ("Snow",         [f"{GRAY}  .-.        {RESET}", f"{GRAY}   )         {RESET}", f"{GRAY}  (          {RESET}", f"{GRAY}   `-'       {RESET}", f"{WHITE} * * * * * {RESET}"]),
    75: ("Hvy Snow",     [f"{GRAY}  .-.        {RESET}", f"{GRAY}   )         {RESET}", f"{GRAY}  (          {RESET}", f"{GRAY}   `-'       {RESET}", f"{WHITE}* * * * * * {RESET}"]),
    80: ("Showers",      [f"{GRAY} _`/\"\".--. . {RESET}", f"{GRAY}  ,\\_(   ).  {RESET}", f"{GRAY}  /((    )  ){RESET}", f"{GRAY}    `-`-)/   {RESET}", f"{BLUE}  ' ' ' '    {RESET}"]),
    81: ("Showers",      [f"{GRAY} _`/\"\".--. . {RESET}", f"{GRAY}  ,\\_(   ).  {RESET}", f"{GRAY}  /((    )  ){RESET}", f"{GRAY}    `-`-)/   {RESET}", f"{BLUE} ' ' ' ' '   {RESET}"]),
    82: ("Hvy Showers",  [f"{GRAY} _`/\"\".--. . {RESET}", f"{GRAY}  ,\\_(   ).  {RESET}", f"{GRAY}  /((    )  ){RESET}", f"{GRAY}    `-`-)/   {RESET}", f"{BLUE}' ' ' ' ' '  {RESET}"]),
    85: ("Snow Showers", [f"{GRAY} _`/\"\".--. . {RESET}", f"{GRAY}  ,\\_(   ).  {RESET}", f"{GRAY}  /((    )  ){RESET}", f"{GRAY}    `-`-)/   {RESET}", f"{WHITE}  * * * * {RESET}"]),
    86: ("Hvy Snow Sh.", [f"{GRAY} _`/\"\".--. . {RESET}", f"{GRAY}  ,\\_(   ).  {RESET}", f"{GRAY}  /((    )  ){RESET}", f"{GRAY}    `-`-)/   {RESET}", f"{WHITE}* * * * * * {RESET}"]),
    95: ("Thunderstorm", [f"{GRAY}     .-.     {RESET}", f"{GRAY}      )      {RESET}", f"{GRAY}     (       {RESET}", f"{GRAY}      `-'    {RESET}", f"{YELLOW}   /_  /_    {RESET}"]),
    96: ("T-Storm+Hail", [f"{GRAY}     .-.     {RESET}", f"{GRAY}      )      {RESET}", f"{GRAY}     (       {RESET}", f"{GRAY}      `-'    {RESET}", f"{YELLOW}  /_  /_ {WHITE}* {RESET}"]),
    99: ("T-Storm+Hail", [f"{GRAY}     .-.     {RESET}", f"{GRAY}      )      {RESET}", f"{GRAY}     (       {RESET}", f"{GRAY}      `-'    {RESET}", f"{YELLOW} /_  /_ {WHITE}* * {RESET}"]),
}
WIND_ARROWS = ["↓", "↙", "←", "↖", "↑", "↗", "→", "↘"]

def wmo_info(code):
    return WMO.get(code, WMO[0])

def wind_arrow(deg):
    return WIND_ARROWS[round(deg / 45) % 8]


# ── Geocodificación (Nominatim / OpenStreetMap) ────────────────────────────────
def geocode(city: str):
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": city, "format": "json", "limit": 1}
    )
    req = urllib.request.Request(url, headers={"User-Agent": "weatr.py/1.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        data = json.loads(r.read())
    if not data:
        raise ValueError(f"Ciudad no encontrada: '{city}'")
    d = data[0]
    return float(d["lat"]), float(d["lon"]), d.get("display_name", city)


# ── Open-Meteo forecast ────────────────────────────────────────────────────────
def fetch_weather(lat: float, lon: float) -> dict:
    params = {
        "latitude":  lat,
        "longitude": lon,
        "current":   "temperature_2m,weathercode,windspeed_10m,winddirection_10m,visibility",
        "hourly":    ("temperature_2m,weathercode,windspeed_10m,"
                      "winddirection_10m,precipitation,precipitation_probability,visibility"),
        "timezone":  "auto",
        "forecast_days": 4,
        "wind_speed_unit": "kmh",
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.loads(r.read())


# ── Franjas horarias ───────────────────────────────────────────────────────────
SLOTS = [
    ("Morning", range(6, 12)),
    ("Noon",    range(12, 18)),
    ("Evening", range(18, 21)),
    ("Night",   range(21, 24)),
]

def slot_stats(data: dict, date_str: str, hours) -> dict | None:
    times = data["hourly"]["time"]
    idxs  = [i for i, t in enumerate(times)
              if t.startswith(date_str) and int(t[11:13]) in hours]
    if not idxs:
        return None
    mid = idxs[len(idxs) // 2]
    h   = data["hourly"]
    return dict(
        temp   = round(h["temperature_2m"][mid]),
        code   = h["weathercode"][mid],
        wind   = round(h["windspeed_10m"][mid]),
        wdir   = round(h["winddirection_10m"][mid]),
        precip = h["precipitation"][mid],
        prob   = round(h["precipitation_probability"][mid]),
        vis    = max(1, round(h["visibility"][mid] / 1000)),
    )


# ── Celda de W caracteres ──────────────────────────────────────────────────────
W = 30   # ancho fijo de cada columna

def make_cell(s) -> list:
    if s is None:
        return [ansi_ljust("  --", W)] * 5
    desc, art = wmo_info(s["code"])
    t_color = get_temp_color(s['temp'])
    
    rows = [
        ansi_ljust(f"{art[0]}  {desc}", W),
        ansi_ljust(f"{art[1]}  {t_color}{s['temp']}{RESET} °C", W),
        ansi_ljust(f"{art[2]}  {wind_arrow(s['wdir'])} {s['wind']} km/h", W),
        ansi_ljust(f"{art[3]}  {s['vis']} km", W),
        ansi_ljust(f"{art[4]}  {s['precip']:.1f} mm | {s['prob']}%", W),
    ]
    return rows


# ── Tabla de un día ────────────────────────────────────────────────────────────
def day_table(data: dict, date_str: str) -> str:
    label  = datetime.strptime(date_str, "%Y-%m-%d").strftime("%a %d %b")   # "Wed 03 Jun"
    cells  = [(name, make_cell(slot_stats(data, date_str, hrs))) for name, hrs in SLOTS]
    N      = len(cells)         # 4
    lbl    = f"  {label}  "     # e.g. "  Wed 03 Jun  "  → 14 chars
    box_w  = len(lbl) + 2       # incl. ┤├  → 16 chars

    inner  = N * W + (N - 1)    # 123
    sep_ne = 2 * W + 2          # posición del separador Noon|Evening = 62

    box_start = sep_ne - box_w // 2   # 62 - 8 = 54
    r0 = " " * box_start + "┌" + "─" * len(lbl) + "┐"

    space = 2 * W + 1  # 61
    ls    = (space - box_w) // 2   # 22
    rs    = space - box_w - ls     # 23
    r1 = ("┌" + "─" * W + "┬" +
          "─" * ls + "┤" + lbl + "├" +
          "─" * rs + "┬" + "─" * W + "┐")

    close_l  = box_w // 2 - 1    # 7  chars de ─ entre └ y ┬
    close_r  = box_w - close_l - 2  # 7  chars de ─ entre ┬ y ┘
    noon_trm = sep_ne - box_w // 2 - (W + 1 + 1)  # chars de Noon antes de └
    eve_trm  = W - (box_w - box_w // 2)            # chars de Eve después de ┘
    r2 = ("│" + "Morning".center(W) + "│" +
          "Noon".center(noon_trm) +
          "└" + "─" * close_l + "┬" + "─" * close_r + "┘" +
          "Evening".center(eve_trm) + "│" +
          "Night".center(W) + "│")

    r3 = "├" + ("─" * W + "┼") * (N - 1) + "─" * W + "┤"

    data_rows = ["│" + "│".join(c[row] for _, c in cells) + "│"
                 for row in range(5)]

    r_bot = "└" + ("─" * W + "┴") * (N - 1) + "─" * W + "┘"

    return "\n".join([r0, r1, r2, r3] + data_rows + [r_bot])


# ── Banner clima actual ────────────────────────────────────────────────────────
def current_banner(data: dict, city: str) -> str:
    c    = data["current"]
    temp = round(c["temperature_2m"])
    code = c["weathercode"]
    wspd = round(c["windspeed_10m"])
    wdir = round(c["winddirection_10m"])
    vis  = max(1, round(c.get("visibility", 10000) / 1000))
    desc, art = wmo_info(code)
    arr = wind_arrow(wdir)
    t_color = get_temp_color(temp)
    
    return "\n".join([
        f"{BOLD}Weather report: {city.lower()}{RESET}",
        "",
        f"   {art[0]}   {desc}",
        f"   {art[1]}   {t_color}{temp}{RESET} °C",
        f"   {art[2]}   {arr} {wspd} km/h",
        f"   {art[3]}   {vis} km",
        f"   {art[4]}   0.0 mm",
    ])


# ── Main ───────────────────────────────────────────────────────────────────────
def main():
    city = " ".join(sys.argv[1:]).strip() or DEFAULT_CITY
    print(f"Consultando clima para: {city}…", end="\r", flush=True)

    try:
        lat, lon, display = geocode(city)
    except Exception as e:
        print(f"\n✗ No se pudo geocodificar '{city}': {e}")
        sys.exit(1)

    try:
        data = fetch_weather(lat, lon)
    except Exception as e:
        print(f"\n✗ Error al consultar Open-Meteo: {e}")
        sys.exit(1)

    print(" " * 60, end="\r")   # limpiar línea de progreso

    print(current_banner(data, city))
    print()
    today = datetime.now()
    for offset in range(3):
        d = (today + timedelta(days=offset)).strftime("%Y-%m-%d")
        print(day_table(data, d))
        print()

    print(f"Location: {display} [{lat:.7f},{lon:.7f}]")
    print()
    print("Powered by Open-Meteo (https://open-meteo.com)")


if __name__ == "__main__":
    main()