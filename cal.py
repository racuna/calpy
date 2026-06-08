#!/usr/bin/env python3
import os
import sys
import calendar
import configparser
import datetime as dt
import requests
import pytz
import logging
import random
import math
import json
import time
import re
import unicodedata
from dateutil.rrule import rrulestr
from icalendar import Calendar

# Evita UnicodeEncodeError al imprimir caracteres raros en algunas terminales
try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

# ------------------------------------------------------------
# Configuración base
# ------------------------------------------------------------
CONFIG_PATH = os.path.expanduser("~/.config/calpy/config.ini")
logging.basicConfig(level=logging.ERROR)

# Colores ANSI
class Colors:
    RESET = '\033[0m'
    BOLD = '\033[1m'
    RED = '\033[91m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    MAGENTA = '\033[95m'
    CYAN = '\033[96m'
    GRAY = '\033[90m'

# ------------------------------------------------------------
# Utilidades
# ------------------------------------------------------------
def load_config():
    config = configparser.ConfigParser(interpolation=None)
    if not os.path.exists(CONFIG_PATH):
        print(f"Config no encontrado: {CONFIG_PATH}")
        sys.exit(1)
    config.read(CONFIG_PATH)
    return config

def fetch_ics(url):
    r = requests.get(url, timeout=10)
    r.raise_for_status()
    return Calendar.from_ical(r.text)

def get_month_range(year, month, tz):
    start = tz.localize(dt.datetime(year, month, 1))
    if month == 12:
        end = tz.localize(dt.datetime(year + 1, 1, 1))
    else:
        end = tz.localize(dt.datetime(year, month + 1, 1))
    return start, end

# ------------------------------------------------------------
# Utilidades robustas: JSON, caché, texto seguro
# ------------------------------------------------------------

CACHE_DIR = os.path.expanduser("~/.cache/calpy")
FINANCIAL_CACHE_PATH = os.path.join(CACHE_DIR, "financial_cache.json")

# Puedes subirlo si ejecutas el script muchas veces al día
FINANCIAL_CACHE_TTL_SECONDS = 15 * 60  # 15 minutos

ANSI_ESCAPE_RE = re.compile(
    r"""
    \x1B
    (?:
        [@-Z\\-_]
        |
        \[
        [0-?]*
        [ -/]*
        [@-~]
    )
    """,
    re.VERBOSE
)


def safe_float(value):
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def fetch_json(url, params=None, timeout=10, headers=None):
    """
    GET JSON con User-Agent y errores claros.
    """
    default_headers = {
        "User-Agent": "calpy/1.0 (+local-script)"
    }
    if headers:
        default_headers.update(headers)

    r = requests.get(url, params=params, timeout=timeout, headers=default_headers)

    # Manejo explícito de rate-limit
    if r.status_code == 429:
        raise RuntimeError(f"Rate limit HTTP 429 en {url}")

    r.raise_for_status()
    return r.json()


def load_json_cache(path, ttl_seconds=None):
    """
    Carga caché JSON. Si ttl_seconds es None, permite caché stale.
    """
    try:
        if not os.path.exists(path):
            return None

        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)

        timestamp = payload.get("_timestamp")
        data = payload.get("data")

        if not data:
            return None

        if ttl_seconds is not None:
            if not timestamp or time.time() - timestamp > ttl_seconds:
                return None

        return data
    except Exception as e:
        logging.error(f"Error leyendo caché {path}: {e}")
        return None


def save_json_cache(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        payload = {
            "_timestamp": time.time(),
            "data": data
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logging.error(f"Error guardando caché {path}: {e}")


def read_text_file_safely(path):
    """
    Lee archivos TXT tolerando BOM, UTF-8 malo, Windows-1252 y Latin-1.
    Nunca lanza UnicodeDecodeError.
    """
    with open(path, "rb") as f:
        raw = f.read()

    encodings = ["utf-8-sig", "utf-8", "cp1252", "latin-1"]

    for enc in encodings:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue

    return raw.decode("utf-8", errors="replace")


def sanitize_text_for_terminal(text, max_len=None):
    """
    Limpia texto para mostrar en terminal:
    - elimina escapes ANSI inyectados
    - elimina caracteres de control, surrogates, bidi invisibles, null bytes, etc.
    - normaliza Unicode
    - asegura compatibilidad con el encoding de stdout
    """
    if text is None:
        return ""

    text = str(text)
    text = text.replace("\ufeff", "")  # BOM
    text = ANSI_ESCAPE_RE.sub("", text)
    text = unicodedata.normalize("NFC", text)

    cleaned = []

    for ch in text:
        category = unicodedata.category(ch)

        # Permitimos tab y saltos por si se reutiliza en otro contexto
        if ch in ("\t", "\n", "\r"):
            cleaned.append(ch)
            continue

        # Categorías Unicode que suelen romper o manipular terminal:
        # Cc control, Cf format/bidi/ZWJ, Cs surrogate, Co private use, Cn unassigned
        if category.startswith("C"):
            continue

        cleaned.append(ch)

    text = "".join(cleaned)

    # Compactar espacios raros
    text = re.sub(r"[ \t]+", " ", text).strip()

    if max_len and len(text) > max_len:
        text = text[:max_len].rstrip() + "…"

    # Forzar que sea imprimible por la terminal actual
    encoding = sys.stdout.encoding or "utf-8"
    text = text.encode(encoding, errors="replace").decode(encoding, errors="replace")

    return text

# ------------------------------------------------------------
# Calendarios y eventos
# ------------------------------------------------------------
# ✨ NUEVO: Agregamos 'cal_type' para saber de qué calendario viene el evento
def collect_events(ics_url, start, end, tz, cal_type="📅"):
    events = {}
    try:
        cal = fetch_ics(ics_url)
        for component in cal.walk("VEVENT"):
            summary = str(component.get("summary", "")).strip()
            dtstart = component.decoded("dtstart")
            
            # ✨ NUEVO: Extraer la hora si existe
            if isinstance(dtstart, dt.datetime):
                time_str = dtstart.astimezone(tz).strftime("%H:%M")
                sort_key = time_str # Para ordenar cronológicamente
                event_date = dtstart.astimezone(tz).date()
            else:
                time_str = "Todo el día"
                sort_key = "00:00" # Para que los de todo el día salgan primero
                event_date = dtstart
            
            if start.date() <= event_date < end.date():
                # ✨ NUEVO: Guardamos una tupla con (clave_orden, hora_mostrar, resumen, tipo_emoji)
                events.setdefault(event_date, []).append((sort_key, time_str, summary, cal_type))
                
    except Exception as e:
        logging.error(f"Error calendario {ics_url}: {e}")
    return events

# ------------------------------------------------------------
# Clima (Open-Meteo)
# ------------------------------------------------------------
def get_weather_emoji(code):
    weather_map = {
        0: "☀️", 1: "🌤️", 2: "⛅", 3: "☁️",
        45: "🌫️", 48: "🌫️",
        51: "🌦️", 53: "🌦️", 55: "🌧️",
        61: "🌧️", 63: "🌧️", 65: "⛈️",
        71: "🌨️", 73: "🌨️", 75: "❄️", 77: "🌨️",
        80: "🌦️", 81: "⛈️", 82: "⛈️",
        85: "🌨️", 86: "❄️",
        95: "⛈️", 96: "⛈️", 99: "⛈️",
    }
    return weather_map.get(code, "🌡️")

def get_weather_description(code):
    weather_desc = {
        0: "Despejado", 1: "Mayormente despejado", 2: "Parcialmente nublado", 3: "Nublado",
        45: "Niebla", 48: "Niebla con escarcha",
        51: "Llovizna ligera", 53: "Llovizna moderada", 55: "Llovizna densa",
        61: "Lluvia ligera", 63: "Lluvia moderada", 65: "Lluvia intensa",
        71: "Nieve ligera", 73: "Nieve moderada", 75: "Nieve intensa", 77: "Granizo",
        80: "Chubascos ligeros", 81: "Chubascos moderados", 82: "Chubascos violentos",
        85: "Chubascos de nieve", 86: "Nieve intensa",
        95: "Tormenta", 96: "Tormenta con granizo", 99: "Tormenta intensa",
    }
    return weather_desc.get(code, "Desconocido")

def fetch_weather_today(config):
    try:
        lat = config.getfloat("location", "latitude")
        lon = config.getfloat("location", "longitude")
        tz = config.get("location", "timezone")
        params = {
            "latitude": lat,
            "longitude": lon,
            "current_weather": True,
            "daily": "temperature_2m_max,temperature_2m_min,sunrise,sunset",
            "timezone": tz
        }
        r = requests.get("https://api.open-meteo.com/v1/forecast", params=params, timeout=10)
        r.raise_for_status()
        data = r.json()
        cw = data.get("current_weather", {})
        daily = data.get("daily", {})
        result = {
            "temp": cw.get("temperature"),
            "wind": cw.get("windspeed"),
            "code": cw.get("weathercode"),
        }
        if daily:
            result["temp_max"] = daily.get("temperature_2m_max", [None])[0]
            result["temp_min"] = daily.get("temperature_2m_min", [None])[0]
            result["sunrise"] = daily.get("sunrise", [None])[0]
            result["sunset"] = daily.get("sunset", [None])[0]
        return result
    except Exception as e:
        logging.error(f"Error clima: {e}")
        return None

# ------------------------------------------------------------
# Astronomía
# ------------------------------------------------------------
def get_moon_phase(date=None):
    if date is None:
        date = dt.date.today()
    ref_date = dt.datetime(2000, 1, 6, 18, 14, 0)
    synodic_month = 29.53058867
    diff = dt.datetime(date.year, date.month, date.day) - ref_date
    days = diff.total_seconds() / 86400.0
    phase = (days % synodic_month) / synodic_month
    return phase

def get_moon_emoji(phase):
    if phase < 0.0625 or phase >= 0.9375:
        return "🌑"
    elif phase < 0.1875:
        return "🌒"
    elif phase < 0.3125:
        return "🌓"
    elif phase < 0.4375:
        return "🌔"
    elif phase < 0.5625:
        return "🌕"
    elif phase < 0.6875:
        return "🌖"
    elif phase < 0.8125:
        return "🌗"
    else:
        return "🌘"

def get_moon_name(phase):
    if phase < 0.0625 or phase >= 0.9375:
        return "Luna nueva"
    elif phase < 0.1875:
        return "Creciente"
    elif phase < 0.3125:
        return "Cuarto creciente"
    elif phase < 0.4375:
        return "Gibosa creciente"
    elif phase < 0.5625:
        return "Luna llena"
    elif phase < 0.6875:
        return "Gibosa menguante"
    elif phase < 0.8125:
        return "Cuarto menguante"
    else:
        return "Menguante"

# ------------------------------------------------------------
# TODO.txt mejorado
# ------------------------------------------------------------
def parse_todo_date(line):
    import re
    match = re.search(r'(\d{4}-\d{2}-\d{2})', line)
    if match:
        try:
            return dt.datetime.strptime(match.group(1), '%Y-%m-%d').date()
        except:
            pass
    return None

def parse_todo_priority(line):
    if line.startswith('(') and len(line) > 2 and line[2] == ')':
        return line[1]
    return None

def parse_todo_file(config):
    tasks = []
    try:
        include_todo = config.getboolean("notes", "include_todo", fallback=True)
        if not include_todo:
            return tasks
        notes_dir = os.path.expanduser(config.get("notes", "directory"))
        todo_filename = config.get("notes", "todo_file", fallback="todo.txt")
        todo_path = os.path.join(notes_dir, todo_filename)
        if not os.path.exists(todo_path):
            return tasks
        with open(todo_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("x "):
                    continue
                task_date = parse_todo_date(line)
                priority = parse_todo_priority(line)
                tasks.append({
                    'text': line,
                    'date': task_date,
                    'priority': priority
                })
        tasks.sort(key=lambda x: (
            x['priority'] if x['priority'] else 'Z',
            x['date'] if x['date'] else dt.date.max
        ))
        return tasks
    except Exception as e:
        logging.error(f"Error todo.txt: {e}")
        return tasks

def get_task_stats(tasks):
    today = dt.date.today()
    overdue = sum(1 for t in tasks if t['date'] and t['date'] < today)
    today_tasks = sum(1 for t in tasks if t['date'] and t['date'] == today)
    upcoming = sum(1 for t in tasks if t['date'] and t['date'] > today)
    no_date = sum(1 for t in tasks if not t['date'])
    return {
        'total': len(tasks),
        'overdue': overdue,
        'today': today_tasks,
        'upcoming': upcoming,
        'no_date': no_date
    }

# ------------------------------------------------------------
# Finanzas robustas: mindicador.cl + CoinGecko + fallbacks
# ------------------------------------------------------------

def fetch_mindicador_data(data):
    try:
        indicadores = fetch_json("https://mindicador.cl/api", timeout=10)
        data["UF"] = safe_float(indicadores.get("uf", {}).get("valor"))
        data["UTM"] = safe_float(indicadores.get("utm", {}).get("valor"))
        data["USD"] = safe_float(indicadores.get("dolar", {}).get("valor"))
    except Exception as e:
        logging.error(f"Error mindicador.cl: {e}")


def fetch_brl_to_clp(data):
    try:
        rates = fetch_json("https://open.er-api.com/v6/latest/BRL", timeout=10)
        if rates.get("result") == "success":
            data["BRL"] = safe_float(rates.get("rates", {}).get("CLP"))
    except Exception as e:
        logging.error(f"Error ExchangeRate BRL: {e}")


def fetch_usd_to_clp_fallback():
    """
    Fallback para obtener USD->CLP si mindicador.cl falla.
    """
    try:
        rates = fetch_json("https://open.er-api.com/v6/latest/USD", timeout=10)
        if rates.get("result") == "success":
            return safe_float(rates.get("rates", {}).get("CLP"))
    except Exception as e:
        logging.error(f"Error ExchangeRate USD: {e}")
    return None


def fetch_crypto_coingecko(data):
    """
    Proveedor primario.
    """
    try:
        crypto = fetch_json(
            "https://api.coingecko.com/api/v3/simple/price",
            params={
                "ids": "bitcoin,bitcoin-cash",
                "vs_currencies": "clp"
            },
            timeout=10
        )

        btc = safe_float(crypto.get("bitcoin", {}).get("clp"))
        bch = safe_float(crypto.get("bitcoin-cash", {}).get("clp"))

        if btc:
            data["BTC"] = btc
        if bch:
            data["BCH"] = bch

    except Exception as e:
        logging.error(f"Error CoinGecko: {e}")


def fetch_coinbase_rate_to_clp(symbol):
    """
    Coinbase:
    GET /v2/exchange-rates?currency=BCH

    Devuelve cuántos CLP vale 1 unidad de la moneda base.
    """
    try:
        payload = fetch_json(
            "https://api.coinbase.com/v2/exchange-rates",
            params={"currency": symbol},
            timeout=10
        )

        rates = payload.get("data", {}).get("rates", {})
        return safe_float(rates.get("CLP"))

    except Exception as e:
        logging.error(f"Error Coinbase {symbol}/CLP: {e}")
        return None


def fetch_binance_usdt(symbol):
    """
    Binance spot ticker.
    symbol esperado: BTCUSDT, BCHUSDT, etc.
    Devuelve precio en USDT.
    """
    try:
        payload = fetch_json(
            "https://api.binance.com/api/v3/ticker/price",
            params={"symbol": symbol},
            timeout=10
        )
        return safe_float(payload.get("price"))
    except Exception as e:
        logging.error(f"Error Binance {symbol}: {e}")
        return None


def fetch_kraken_usd(pair):
    """
    Kraken public ticker.
    pair esperado: XBTUSD, BCHUSD, etc.
    Devuelve último precio en USD.
    """
    try:
        payload = fetch_json(
            "https://api.kraken.com/0/public/Ticker",
            params={"pair": pair},
            timeout=10
        )

        result = payload.get("result", {})
        if not result:
            return None

        # Kraken devuelve claves variables, tomamos la primera
        first_key = next(iter(result))
        ticker = result[first_key]

        # Campo c = last trade closed [price, lot volume]
        last_price = ticker.get("c", [None])[0]
        return safe_float(last_price)

    except Exception as e:
        logging.error(f"Error Kraken {pair}: {e}")
        return None


def fill_crypto_fallbacks(data):
    """
    Completa BTC/BCH si CoinGecko falló o vino incompleto.
    Orden:
    1. Coinbase directo a CLP.
    2. Kraken USD * USDCLP.
    3. Binance USDT * USDCLP.
    """

    usd_to_clp = data.get("USD") or fetch_usd_to_clp_fallback()

    crypto_map = {
        "BTC": {
            "coinbase": "BTC",
            "kraken": "XBTUSD",
            "binance": "BTCUSDT"
        },
        "BCH": {
            "coinbase": "BCH",
            "kraken": "BCHUSD",
            "binance": "BCHUSDT"
        }
    }

    for asset, providers in crypto_map.items():
        if data.get(asset):
            continue

        # 1. Coinbase directo a CLP
        price_clp = fetch_coinbase_rate_to_clp(providers["coinbase"])
        if price_clp:
            data[asset] = price_clp
            continue

        if not usd_to_clp:
            continue

        # 2. Kraken USD
        price_usd = fetch_kraken_usd(providers["kraken"])
        if price_usd:
            data[asset] = price_usd * usd_to_clp
            continue

        # 3. Binance USDT, aproximado como USD
        price_usdt = fetch_binance_usdt(providers["binance"])
        if price_usdt:
            data[asset] = price_usdt * usd_to_clp
            continue


def fetch_financial_data():
    """
    Versión robusta con caché y fallbacks.

    Retorna:
    {
        'UF': ...,
        'UTM': ...,
        'USD': ...,
        'BRL': ...,
        'BTC': ...,
        'BCH': ...
    }
    """

    # 1. Si hay caché fresca, usarla directamente.
    # Esto evita rate limits si ejecutas el script muchas veces.
    cached_fresh = load_json_cache(
        FINANCIAL_CACHE_PATH,
        ttl_seconds=FINANCIAL_CACHE_TTL_SECONDS
    )

    if cached_fresh:
        return cached_fresh

    data = {}

    # 2. Intentar datos frescos
    fetch_mindicador_data(data)
    fetch_brl_to_clp(data)
    fetch_crypto_coingecko(data)
    fill_crypto_fallbacks(data)

    # 3. Si falta algo, completar con caché antigua si existe
    cached_stale = load_json_cache(FINANCIAL_CACHE_PATH, ttl_seconds=None)

    if cached_stale:
        for key, value in cached_stale.items():
            if data.get(key) is None and value is not None:
                data[key] = value

    # 4. Guardar si obtuvimos algo útil
    if data:
        save_json_cache(FINANCIAL_CACHE_PATH, data)

    return data

# ------------------------------------------------------------
# Cita del día robusta
# ------------------------------------------------------------

def get_random_quote(config):
    try:
        notes_dir = os.path.expanduser(config.get("notes", "directory"))

        if not os.path.exists(notes_dir):
            return None

        exclude_files = {
            "todo.txt",
            "todo.txt.bak"
        }

        exclude_dirs = {
            ".backup",
            ".stfolder",
            ".git",
            "__pycache__"
        }

        quotes = []

        for root, dirs, files in os.walk(notes_dir):
            dirs[:] = [d for d in dirs if d not in exclude_dirs]

            for file in files:
                if not file.lower().endswith(".txt"):
                    continue

                if file in exclude_files:
                    continue

                file_path = os.path.join(root, file)

                try:
                    content = read_text_file_safely(file_path)

                    for raw_line in content.splitlines():
                        line = sanitize_text_for_terminal(raw_line, max_len=500)

                        if not line:
                            continue

                        if line.startswith("#"):
                            continue

                        quotes.append(line)

                except Exception as e:
                    logging.error(f"Error leyendo cita desde {file_path}: {e}")
                    continue

        if quotes:
            return random.choice(quotes)

        return None

    except Exception as e:
        logging.error(f"Error citas: {e}")
        return None

# ------------------------------------------------------------
# Renderizado
# ------------------------------------------------------------
def render_calendar(year, month, events, holidays):
    cal = calendar.Calendar(calendar.MONDAY)
    today = dt.date.today()
    month_name = calendar.month_name[month]
    title = f"{month_name} {year}"
    print(f"\n{Colors.BOLD}{Colors.CYAN}{title.center(28)}{Colors.RESET}")
    print(f"{Colors.BOLD}Lu Ma Mi Ju Vi Sa Do{Colors.RESET}")
    for week in cal.monthdayscalendar(year, month):
        line = ""
        for i, day in enumerate(week):
            if day == 0:
                line += "   "
            else:
                date = dt.date(year, month, day)
                if date in holidays:
                    line += f"{Colors.RED}{Colors.BOLD}{day:2d}*{Colors.RESET}"
                elif date == today:
                    line += f"{Colors.GREEN}{Colors.BOLD}{day:2d}○{Colors.RESET}"
                elif date in events:
                    line += f"{Colors.BLUE}{day:2d}•{Colors.RESET}"
                elif i >= 5:
                    line += f"{Colors.GRAY}{day:2d} {Colors.RESET}"
                else:
                    line += f"{day:2d} "
        print(line)
    print(f"\n{Colors.GRAY}Leyenda: {Colors.GREEN}○ Hoy{Colors.RESET}  "
          f"{Colors.BLUE}• Evento{Colors.RESET}  {Colors.RED}* Feriado{Colors.RESET}")

# ------------------------------------------------------------
# Main
# ------------------------------------------------------------
def main():
    config = load_config()
    now = dt.datetime.now()
    year = now.year
    month = now.month
    tz = pytz.timezone(config.get("location", "timezone"))
    today = dt.date.today()

    # Saludo inicial
    day_name = calendar.day_name[now.weekday()]
    print(f"\n{Colors.BOLD}{Colors.CYAN}Buenos días! Hoy es {day_name.capitalize()} {now.day} de {calendar.month_name[month]} de {year}{Colors.RESET}")
    
    iso_cal = now.date().isocalendar()
    day_of_year = now.date().timetuple().tm_yday
    print(f"{Colors.GRAY}Semana {iso_cal[1]} · Día {day_of_year} de {year}{Colors.RESET}")

    moon_phase = get_moon_phase()
    moon_emoji = get_moon_emoji(moon_phase)
    moon_name = get_moon_name(moon_phase)
    print(f"{Colors.GRAY}{moon_emoji} {moon_name}{Colors.RESET}")

    start, end = get_month_range(year, month, tz)
    holidays = {}
    events = {}

    # ✨ NUEVO: Diccionario para asignar emojis/colores según el nombre del calendario en tu config.ini
    TYPE_INDICATORS = {
        "work": f"{Colors.YELLOW}💼{Colors.RESET}",
        "trabajo": f"{Colors.YELLOW}💼{Colors.RESET}",
        "personal": f"{Colors.GREEN}🏠{Colors.RESET}",
        "holidays": f"{Colors.RED}🎉{Colors.RESET}",
        "feriados": f"{Colors.RED}🎉{Colors.RESET}",
        "extra": f"{Colors.CYAN}✨{Colors.RESET}",
        "extras": f"{Colors.CYAN}✨{Colors.RESET}"
    }

    # Procesar calendarios principales
    for key, url in config["calendars"].items():
        if key == "extra_cals":
            continue
        
        # ✨ NUEVO: Elegir el indicador basado en el nombre del calendario (en minúsculas)
        indicator = TYPE_INDICATORS.get(key.lower(), f"{Colors.GRAY}📅{Colors.RESET}")
        
        ev = collect_events(url, start, end, tz, cal_type=indicator)
        if key.lower() in ["holidays", "feriados"]:
            holidays.update(ev)
        else:
            for d, items in ev.items():
                events.setdefault(d, []).extend(items)

    # Procesar calendarios extra
    if config.has_option("calendars", "extra_cals"):
        extra_cals_raw = config.get("calendars", "extra_cals").strip()
        if extra_cals_raw:
            extra_urls = [u.strip() for u in extra_cals_raw.replace('\n', ',').split(',') if u.strip()]
            for url in extra_urls:
                ev = collect_events(url, start, end, tz, cal_type=TYPE_INDICATORS.get("extra"))
                for d, items in ev.items():
                    events.setdefault(d, []).extend(items)

    # Cuenta regresiva al próximo feriado
    next_holiday = None
    for d in sorted(holidays.keys()):
        if d >= today:
            next_holiday = d
            break
    if next_holiday:
        days_until = (next_holiday - today).days
        if days_until == 0:
            print(f"{Colors.RED}{Colors.BOLD}🎉 Hoy es feriado!{Colors.RESET}")
        else:
            print(f"{Colors.GRAY}Próximo feriado: {next_holiday.strftime('%d/%m')} ({days_until} días){Colors.RESET}")

    render_calendar(year, month, events, holidays)

    # ✨ NUEVO: Renderizado de eventos separado (Hoy vs Próximos)
    print(f"\n{Colors.BOLD}Eventos próximos:{Colors.RESET}")
    
    # 1. Eventos de HOY
    today_events = events.get(today, [])
    if today_events:
        today_events.sort(key=lambda x: x[0]) # Ordenar por hora
        for sort_key, time_str, summary, indicator in today_events:
            time_display = f"{Colors.BOLD}{time_str}{Colors.RESET}" if time_str != "Todo el día" else f"{Colors.GRAY}Todo el día{Colors.RESET}"
            print(f"  {Colors.GREEN}Hoy{Colors.RESET} {time_display} {indicator} {summary}")
    else:
        print(f"  {Colors.GRAY}No hay eventos para hoy.{Colors.RESET}")

    # ✨ NUEVO: Separador visual
    print(f"\n{Colors.GRAY}{'─' * 45} Próximos días {'─' * 45}{Colors.RESET}")

    # 2. Eventos FUTUROS
    displayed = 0
    for d in sorted(events):
        if d > today and displayed < 10:
            day_events = events[d]
            day_events.sort(key=lambda x: x[0]) # Ordenar por hora
            for sort_key, time_str, summary, indicator in day_events:
                day_name_short = calendar.day_name[d.weekday()][:3]
                time_display = f"{Colors.BOLD}{time_str}{Colors.RESET}" if time_str != "Todo el día" else f"{Colors.GRAY}Todo el día{Colors.RESET}"
                print(f"  {Colors.CYAN}{day_name_short} {d.strftime('%d/%m')}{Colors.RESET} {time_display} {indicator} {summary}")
                displayed += 1

    # Clima
    if config.getboolean("weather", "enabled", fallback=True):
        weather = fetch_weather_today(config)
        if weather:
            emoji = get_weather_emoji(weather['code'])
            desc = get_weather_description(weather['code'])
            print(f"\n{Colors.BOLD}Clima hoy:{Colors.RESET} {emoji} {desc}")
            print(f"  Actual: {Colors.YELLOW}{weather['temp']:.1f}°C{Colors.RESET}", end="")
            if weather.get('temp_min') is not None and weather.get('temp_max') is not None:
                print(f"  |  Min: {Colors.BLUE}{weather['temp_min']:.1f}°C{Colors.RESET}"
                      f"  Max: {Colors.RED}{weather['temp_max']:.1f}°C{Colors.RESET}")
            else:
                print()
            print(f"  Viento: {weather['wind']:.1f} km/h")
            if weather.get('sunrise') and weather.get('sunset'):
                sunrise = weather['sunrise'].split('T')[1] if 'T' in weather['sunrise'] else weather['sunrise']
                sunset = weather['sunset'].split('T')[1] if 'T' in weather['sunset'] else weather['sunset']
                print(f"  🌅 Amanecer: {Colors.YELLOW}{sunrise}{Colors.RESET}  |  🌇 Atardecer: {Colors.MAGENTA}{sunset}{Colors.RESET}")

    # Finanzas
    if config.getboolean("financial", "enabled", fallback=True):
        fin_data = fetch_financial_data()
        if fin_data:
            print(f"\n{Colors.BOLD}Indicadores financieros:{Colors.RESET}")
            if fin_data.get('USD'):
                print(f"  💵 USD: {Colors.GREEN}${fin_data['USD']:,.2f}{Colors.RESET}", end="")
            if fin_data.get('UF'):
                print(f"  |  🏠 UF: {Colors.YELLOW}${fin_data['UF']:,.2f}{Colors.RESET}", end="")
            if fin_data.get('UTM'):
                print(f"  |  📊 UTM: {Colors.CYAN}${fin_data['UTM']:,.0f}{Colors.RESET}")
            else:
                print()
            if fin_data.get('BRL'):
                print(f"  🇧🇷 BRL: {Colors.GREEN}R$ 1 = ${fin_data['BRL']:,.2f} CLP{Colors.RESET}", end="")
            if fin_data.get('BTC'):
                print(f"  |  ₿ BTC: {Colors.MAGENTA}${fin_data['BTC']:,.0f}{Colors.RESET}", end="")
            if fin_data.get('BCH'):
                print(f"  |  🪙 BCH: {Colors.YELLOW}${fin_data['BCH']:,.0f}{Colors.RESET}")
            else:
                print()

    # Tareas
    tasks = parse_todo_file(config)
    if tasks:
        stats = get_task_stats(tasks)
        print(f"\n{Colors.BOLD}Tareas pendientes:{Colors.RESET} {Colors.GRAY}({stats['total']} total){Colors.RESET}")
        if stats['overdue'] > 0:
            print(f"  {Colors.RED}⚠️  {stats['overdue']} vencida{'' if stats['overdue'] == 1 else 's'}{Colors.RESET}")
        if stats['today'] > 0:
            print(f"  {Colors.GREEN}✓ {stats['today']} para hoy{Colors.RESET}")
        print()
        for i, t in enumerate(tasks, 1):
            task_text = t['text']
            task_date = t['date']
            priority = t['priority']
            if task_date and task_date < today:
                color = Colors.RED
                prefix = "⚠️ "
            elif task_date and task_date == today:
                color = Colors.GREEN
                prefix = "✓ "
            else:
                color = Colors.YELLOW
                prefix = "• "
            priority_str = f"{Colors.MAGENTA}({priority}){Colors.RESET} " if priority else ""
            print(f"  {color}{prefix}{Colors.RESET}{priority_str}{task_text}")

    # Cita del día
    if config.getboolean("quotes", "enabled", fallback=True):
        quote = get_random_quote(config)
        if quote:
            quote = sanitize_text_for_terminal(quote, max_len=500)
            print(f"\n{Colors.BOLD}💭 Cita del día:{Colors.RESET}")
            print(f"  {Colors.GRAY}{quote}{Colors.RESET}")
    print()

if __name__ == "__main__":
    main()