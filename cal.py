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
import re
from urllib.parse import urlparse
from dateutil.rrule import rrulestr
from icalendar import Calendar
# ------------------------------------------------------------
# Configuracion base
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
    ORANGE = '\033[38;5;208m'
# ------------------------------------------------------------
# Utilidades
# ------------------------------------------------------------
def load_config():
    config = configparser.ConfigParser(interpolation=None)
    if not os.path.exists(CONFIG_PATH):
        print("Config no encontrado: " + CONFIG_PATH)
        sys.exit(1)
    config.read(CONFIG_PATH)
    return config

def validate_calendar_url(url):
    """
    Valida que la URL del calendario tenga el formato correcto.
    Retorna (es_valida, mensaje_error)
    """
    # 1. Verificar que sea una URL valida
    parsed = urlparse(url.strip())
    if not parsed.scheme or not parsed.netloc:
        return False, "URL malformada: no es una URL valida"
    # 2. Verificar que use HTTPS (seguridad)
    if parsed.scheme != 'https':
        return False, "URL insegura: debe usar HTTPS, no " + parsed.scheme
    # 3. Verificar que termine en .ics o sea un endpoint conocido de calendario
    path = parsed.path.lower()
    known_calendar_hosts = [
        'calendar.google.com',
        'outlook.office365.com',
        'outlook.live.com',
        'calendar.zoho.com',
        'calendar.yahoo.com',
        'icloud.com',
        'caldav',
    ]
    is_known_host = any(host in parsed.netloc.lower() for host in known_calendar_hosts)
    has_ics_extension = path.endswith('.ics')
    if not has_ics_extension and not is_known_host:
        msg = (
            "URL no reconocida como calendario ICS. "
            "Debe terminar en .ics o ser de un proveedor conocido "
            "(Google Calendar, Outlook, Zoho, etc.)"
        )
        return False, msg
    # 4. Validaciones especificas por proveedor
    if 'calendar.google.com' in parsed.netloc.lower():
        if '/ical/' not in path and '/public/' not in path and '/private-' not in path:
            msg = (
                "URL de Google Calendar no parece ser un link de exportacion ICS. "
                "Asegurate de obtener el link desde 'Configuracion del calendario' -> "
                "'Integrar calendario' -> 'URL publica en formato iCal'"
            )
            return False, msg
    if 'outlook.office365.com' in parsed.netloc.lower() or 'outlook.live.com' in parsed.netloc.lower():
        if '/calendar.ics' not in path and '/owa/calendar/' not in path:
            msg = (
                "URL de Outlook no parece ser un link de exportacion ICS. "
                "Asegurate de obtener el link desde 'Compartir' -> "
                "'Publicar este calendario' -> 'Enlaces ICS'"
            )
            return False, msg
    if 'calendar.zoho.com' in parsed.netloc.lower():
        if '/ical/' not in path:
            msg = (
                "URL de Zoho Calendar no parece ser un link de exportacion ICS. "
                "Asegurate de obtener el link desde 'Configuracion' -> "
                "'Exportar calendario' -> 'Formato iCal'"
            )
            return False, msg
    return True, None

def fetch_ics(url):
    """
    Descarga y valida el contenido ICS de una URL.
    Retorna (Calendar_obj, error_msg)
    """
    try:
        # Intentar conexion
        r = requests.get(url, timeout=15)
        r.raise_for_status()
    except requests.exceptions.Timeout:
        msg = (
            "Tiempo de espera agotado (15s). "
            "El servidor no respondio. Verifica tu conexion a internet "
            "o que el calendario siga disponible."
        )
        return None, msg
    except requests.exceptions.ConnectionError:
        msg = (
            "Error de conexion. No se pudo conectar al servidor. "
            "Verifica tu conexion a internet o que el dominio sea correcto."
        )
        return None, msg
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code
        if status == 401:
            msg = (
                "Error 401 - No autorizado. El calendario requiere autenticacion "
                "o el link ha expirado. Vuelve a generar el link de compartir desde "
                "la configuracion del calendario."
            )
        elif status == 403:
            msg = (
                "Error 403 - Prohibido. No tienes permiso para acceder a este calendario "
                "o el link de compartir ha sido revocado. Genera un nuevo link ICS."
            )
        elif status == 404:
            msg = (
                "Error 404 - No encontrado. El calendario no existe o fue eliminado. "
                "Verifica que la URL sea correcta o que el calendario siga activo."
            )
        elif status == 410:
            msg = (
                "Error 410 - Eliminado permanentemente. Este calendario fue eliminado "
                "y ya no esta disponible. Elimina esta URL de tu config.ini."
            )
        elif status >= 500:
            msg = (
                "Error " + str(status) + " - Problema en el servidor del proveedor. "
                "Intenta nuevamente mas tarde. Si persiste, contacta al soporte del servicio."
            )
        else:
            msg = (
                "Error HTTP " + str(status) + ": " + e.response.reason + ". "
                "No se pudo descargar el calendario."
            )
        return None, msg
    except requests.exceptions.RequestException as e:
        msg = (
            "Error de red: " + str(e) + ". "
            "Verifica tu conexion a internet y que la URL sea accesible."
        )
        return None, msg
    # Validar que el contenido sea un ICS valido
    content = r.text
    # Verificar que no este vacio
    if not content or not content.strip():
        msg = (
            "El calendario descargado esta vacio. "
            "El servidor respondio pero no entrego datos. "
            "Puede ser un calendario sin eventos o un problema temporal."
        )
        return None, msg
    # Verificar que tenga el formato iCalendar basico
    if 'BEGIN:VCALENDAR' not in content:
        msg = (
            "El contenido descargado NO es un calendario ICS valido. "
            "Falta 'BEGIN:VCALENDAR'. Posibles causas:\n"
            "    - La URL apunta a una pagina web en lugar de un archivo .ics\n"
            "    - El calendario fue movido o eliminado\n"
            "    - El proveedor cambio el formato de exportacion\n"
            "    Solucion: Ve al calendario original y obten un nuevo link de exportacion ICS."
        )
        return None, msg
    if 'END:VCALENDAR' not in content:
        msg = (
            "El archivo ICS esta incompleto (falta 'END:VCALENDAR'). "
            "Puede deberse a una descarga interrumpida o un problema del servidor. "
            "Intenta nuevamente mas tarde."
        )
        return None, msg
    # Intentar parsear con icalendar
    try:
        cal = Calendar.from_ical(content)
    except Exception as e:
        msg = (
            "Error al parsear el calendario ICS: " + str(e) + ". "
            "El archivo tiene formato invalido o esta corrupto. "
            "Intenta descargar manualmente el .ics desde el navegador para verificar."
        )
        return None, msg
    return cal, None

def get_month_range(year, month, tz):
    start = tz.localize(dt.datetime(year, month, 1))
    if month == 12:
        end = tz.localize(dt.datetime(year + 1, 1, 1))
    else:
        end = tz.localize(dt.datetime(year, month + 1, 1))
    return start, end

# ------------------------------------------------------------
# Calendarios y eventos
# ------------------------------------------------------------
def expand_occurrences(component, start, end, tz):
    """
    Expande un VEVENT (puntual o recurrente) en una lista de ocurrencias
    dentro del rango [start, end).
    Retorna lista de tuplas: (sort_key, time_str, event_date)
    """
    occurrences = []

    dtstart = component.decoded("dtstart")
    is_all_day = not isinstance(dtstart, dt.datetime)

    # --- Duración del evento ---
    if "dtend" in component:
        dtend = component.decoded("dtend")
        if is_all_day:
            duration = dt.timedelta(days=(dtend - dtstart).days)
        else:
            duration = dtend - dtstart
    elif "duration" in component:
        duration = component.decoded("duration").dt
    else:
        duration = dt.timedelta(days=1) if is_all_day else dt.timedelta(hours=1)

    # --- Fechas excluidas (EXDATE) ---
    exdates = set()
    if "exdate" in component:
        exdate_prop = component.decoded("exdate")
        # Convertir a lista si no lo es
        if not isinstance(exdate_prop, list):
            exdate_prop = [exdate_prop]
        for ex_item in exdate_prop:
            # ex_item puede ser datetime, date, o vDDDLists (iterable)
            if hasattr(ex_item, '__iter__') and not isinstance(ex_item, (dt.datetime, dt.date, str)):
                # Es iterable (como vDDDLists), iterar sobre él
                for ex in ex_item:
                    if isinstance(ex, dt.datetime):
                        exdates.add(ex.astimezone(tz).date())
                    elif isinstance(ex, dt.date):
                        exdates.add(ex)
            else:
                # Es un solo datetime o date
                if isinstance(ex_item, dt.datetime):
                    exdates.add(ex_item.astimezone(tz).date())
                elif isinstance(ex_item, dt.date):
                    exdates.add(ex_item)

    # --- Convertir dtstart a naive (en hora local del usuario) para RRULE ---
    if isinstance(dtstart, dt.datetime):
        if dtstart.tzinfo is not None:
            dtstart_local = dtstart.astimezone(tz).replace(tzinfo=None)
        else:
            dtstart_local = dtstart
        dtstart_naive = dtstart_local
    else:
        dtstart_naive = dt.datetime.combine(dtstart, dt.time.min)

    # --- Generar ocurrencias base (todas naive) ---
    base_dates = []

    # 1) Expandir RRULE
    if "rrule" in component:
        rrule_prop = component.decoded("rrule")
        rrule_str = rrule_prop.to_ical().decode("utf-8")
        # Formato naive: sin Z, sin offset
        dtstart_str = dtstart_naive.strftime("%Y%m%dT%H%M%S")
        full_rrule = f"DTSTART:{dtstart_str}\nRRULE:{rrule_str}"

        try:
            rule = rrulestr(full_rrule, ignoretz=True)
            # Window también naive
            window_start = start.replace(tzinfo=None) if isinstance(start, dt.datetime) else dt.datetime.combine(start, dt.time.min)
            window_end = end.replace(tzinfo=None) if isinstance(end, dt.datetime) else dt.datetime.combine(end, dt.time.min)
            for occ in rule.between(window_start, window_end, inc=True):
                base_dates.append(occ)
        except Exception as e:
            logging.error(f"Error expandiendo RRULE: {e}")
            # Fallback: al menos el DTSTART original
            base_dates.append(dtstart_naive)
    else:
        # Sin RRULE: solo el DTSTART
        base_dates.append(dtstart_naive)

    # 2) RDATE (fechas adicionales explícitas)
    if "rdate" in component:
        rdate_prop = component.decoded("rdate")
        if not isinstance(rdate_prop, list):
            rdate_prop = [rdate_prop]
        for rd_list in rdate_prop:
            if not isinstance(rd_list, list):
                rd_list = [rd_list]
            for rd in rd_list:
                if isinstance(rd, dt.datetime):
                    if rd.tzinfo is not None:
                        rd = rd.astimezone(tz).replace(tzinfo=None)
                    base_dates.append(rd)
                else:
                    base_dates.append(dt.datetime.combine(rd, dt.time.min))

    # --- Construir ocurrencias finales ---
    seen = set()
    start_date = start.date() if isinstance(start, dt.datetime) else start
    end_date = end.date() if isinstance(end, dt.datetime) else end

    for occ_naive in base_dates:
        occ_date = occ_naive.date()
        if occ_date in exdates:
            continue
        if not (start_date <= occ_date < end_date):
            continue
        if occ_date in seen:
            continue
        seen.add(occ_date)

        if is_all_day:
            time_str = "Todo el dia"
            sort_key = "00:00"
        else:
            time_str = occ_naive.strftime("%H:%M")
            sort_key = time_str

        occurrences.append((sort_key, time_str, occ_date))

    return occurrences


def collect_events(ics_url, start, end, tz, cal_type="📅", cal_name="desconocido"):
    events = {}

    is_valid, error_msg = validate_calendar_url(ics_url)
    if not is_valid:
        return events, f"[{cal_name}] {error_msg}"

    cal, error_msg = fetch_ics(ics_url)
    if error_msg or cal is None:
        return events, f"[{cal_name}] {error_msg or 'Error desconocido'}"

    try:
        events_count = 0
        for component in cal.walk("VEVENT"):
            summary = str(component.get("summary", "")).strip()

            for sort_key, time_str, event_date in expand_occurrences(component, start, end, tz):
                events.setdefault(event_date, []).append((sort_key, time_str, summary, cal_type))
                events_count += 1

        return events, None
    except Exception as e:
        return events, f"[{cal_name}] Error procesando eventos: {str(e)}"

# ------------------------------------------------------------
# Clima (Open-Meteo)
# ------------------------------------------------------------
def get_weather_emoji(code):
    weather_map = {
        0: "\u2600\uFE0F", 1: "\U0001F324\uFE0F", 2: "\u26C5", 3: "\u2601\uFE0F",
        45: "\U0001F32B\uFE0F", 48: "\U0001F32B\uFE0F",
        51: "\U0001F326\uFE0F", 53: "\U0001F326\uFE0F", 55: "\U0001F327\uFE0F",
        61: "\U0001F327\uFE0F", 63: "\U0001F327\uFE0F", 65: "\u26C8\uFE0F",
        71: "\U0001F328\uFE0F", 73: "\U0001F328\uFE0F", 75: "\u2744\uFE0F", 77: "\U0001F328\uFE0F",
        80: "\U0001F326\uFE0F", 81: "\u26C8\uFE0F", 82: "\u26C8\uFE0F",
        85: "\U0001F328\uFE0F", 86: "\u2744\uFE0F",
        95: "\u26C8\uFE0F", 96: "\u26C8\uFE0F", 99: "\u26C8\uFE0F",
    }
    return weather_map.get(code, "\U0001F321\uFE0F")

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
        logging.error("Error clima: " + str(e))
        return None

# ------------------------------------------------------------
# Astronomia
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
        return "\U0001F311"
    elif phase < 0.1875:
        return "\U0001F312"
    elif phase < 0.3125:
        return "\U0001F313"
    elif phase < 0.4375:
        return "\U0001F314"
    elif phase < 0.5625:
        return "\U0001F315"
    elif phase < 0.6875:
        return "\U0001F316"
    elif phase < 0.8125:
        return "\U0001F317"
    else:
        return "\U0001F318"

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
        logging.error("Error todo.txt: " + str(e))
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
# Finanzas (mindicador.cl + CoinGecko)
# ------------------------------------------------------------
def fetch_financial_data():
    data = {}
    try:
        r = requests.get("https://findic.cl/api", timeout=10)
        r.raise_for_status()
        indicadores = r.json()
        data['UF'] = indicadores.get('uf', {}).get('valor')
        data['UTM'] = indicadores.get('utm', {}).get('valor')
        data['USD'] = indicadores.get('dolar', {}).get('valor')
    except Exception as e:
        logging.error("Error mindicador.cl: " + str(e))
    try:
        r = requests.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": "bitcoin,bitcoin-cash", "vs_currencies": "clp"},
            timeout=10
        )
        r.raise_for_status()
        crypto = r.json()
        data['BTC'] = crypto.get('bitcoin', {}).get('clp')
        data['BCH'] = crypto.get('bitcoin-cash', {}).get('clp')
    except Exception as e:
        logging.error("Error CoinGecko: " + str(e))
    try:
        r = requests.get("https://open.er-api.com/v6/latest/BRL", timeout=10)
        r.raise_for_status()
        rates = r.json()
        if rates.get('result') == 'success':
            brl_to_clp = rates.get('rates', {}).get('CLP')
            data['BRL'] = brl_to_clp
    except Exception as e:
        logging.error("Error ExchangeRate: " + str(e))
    return data

# ------------------------------------------------------------
# Cita del dia
# ------------------------------------------------------------
def get_random_quote(config):
    try:
        notes_dir = os.path.expanduser(config.get("notes", "directory"))
        if not os.path.exists(notes_dir):
            return None
        exclude_files = {'todo.txt', 'todo.txt.bak'}
        exclude_dirs = {'.backup', '.stfolder'}
        quotes = []
        for root, dirs, files in os.walk(notes_dir):
            dirs[:] = [d for d in dirs if d not in exclude_dirs]
            for file in files:
                if file.endswith('.txt') and file not in exclude_files:
                    file_path = os.path.join(root, file)
                    try:
                        with open(file_path, 'r', encoding='utf-8') as f:
                            lines = f.readlines()
                        for line in lines:
                            line = line.strip()
                            if line and not line.startswith('#'):
                                quotes.append(line)
                    except:
                        continue
        if quotes:
            return random.choice(quotes)
        return None
    except Exception as e:
        logging.error("Error citas: " + str(e))
        return None

# ------------------------------------------------------------
# Progreso del año
# ------------------------------------------------------------
def render_year_progress(year, day_of_year):
    """
    Renderiza el porcentaje y barra de progreso de lo que va del año.
    Considera años bisiestos (366 días) vs normales (365 días).
    """
    total_days = 366 if calendar.isleap(year) else 365
    # Porcentaje con 1 decimal
    percentage = (day_of_year / total_days) * 100
    # Barra de 25 caracteres
    bar_width = 25
    filled = int(round(bar_width * percentage / 100))
    empty = bar_width - filled
    # Caracteres de la barra
    filled_char = "█"
    empty_char = "░"
    bar = filled_char * filled + empty_char * empty
    # Color dinámico según el progreso
    if percentage < 33:
        color = Colors.GREEN
    elif percentage < 66:
        color = Colors.YELLOW
    elif percentage < 90:
        color = Colors.ORANGE
    else:
        color = Colors.RED
    # Formato: [████████████░░░░░░░░░░░░░] 50.0% (182/365 días)
    progress_line = (
        Colors.GRAY + "  Progreso del año: " + Colors.RESET
        + color + Colors.BOLD + "[" + bar + "]" + Colors.RESET
        + " " + color + Colors.BOLD + "{:5.1f}%".format(percentage) + Colors.RESET
        + " " + Colors.GRAY + "(" + str(day_of_year) + "/" + str(total_days) + " días)" + Colors.RESET
    )
    print(progress_line)

# ------------------------------------------------------------
# Renderizado
# ------------------------------------------------------------
def render_calendar(year, month, events, holidays):
    cal = calendar.Calendar(calendar.MONDAY)
    today = dt.date.today()
    month_name = calendar.month_name[month]
    title = month_name + " " + str(year)
    print("\n" + Colors.BOLD + Colors.CYAN + title.center(28) + Colors.RESET)
    print(Colors.BOLD + "Lu Ma Mi Ju Vi Sa Do" + Colors.RESET)
    for week in cal.monthdayscalendar(year, month):
        line = ""
        for i, day in enumerate(week):
            if day == 0:
                line += "   "
            else:
                date = dt.date(year, month, day)
                if date in holidays:
                    line += Colors.RED + Colors.BOLD + "{:2d}".format(day) + "*" + Colors.RESET
                elif date == today:
                    line += Colors.GREEN + Colors.BOLD + "{:2d}".format(day) + "\u25CB" + Colors.RESET
                elif date in events:
                    line += Colors.BLUE + "{:2d}".format(day) + "\u2022" + Colors.RESET
                elif i >= 5:
                    line += Colors.GRAY + "{:2d}".format(day) + " " + Colors.RESET
                else:
                    line += "{:2d}".format(day) + " "
        print(line)
    print("\n" + Colors.GRAY + "Leyenda: " + Colors.GREEN + "\u25CB Hoy" + Colors.RESET + "  "
          + Colors.BLUE + "\u2022 Evento" + Colors.RESET + "  " + Colors.RED + "* Feriado" + Colors.RESET)


def deduplicate_events(events):
    """
    Elimina eventos duplicados (mismo día, hora, título) que aparecen
    en múltiples calendarios, manteniendo solo el primer indicador encontrado.
    """
    deduped = {}
    for date, event_list in events.items():
        seen = {}
        for sort_key, time_str, summary, indicator in event_list:
            key = (sort_key, time_str, summary)
            if key not in seen:
                seen[key] = (sort_key, time_str, summary, indicator)
        deduped[date] = list(seen.values())
    return deduped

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
    print("\n" + Colors.BOLD + Colors.CYAN + "Buenos dias! Hoy es " + day_name.capitalize() + " " + str(now.day) + " de " + calendar.month_name[month] + " de " + str(year) + Colors.RESET)
    iso_cal = now.date().isocalendar()
    day_of_year = now.date().timetuple().tm_yday
    print(Colors.GRAY + "Semana " + str(iso_cal[1]) + " \u00B7 Dia " + str(day_of_year) + " de " + str(year) + Colors.RESET)
    # NUEVO: Progreso del año con barra de carga
    render_year_progress(year, day_of_year)
    moon_phase = get_moon_phase()
    moon_emoji = get_moon_emoji(moon_phase)
    moon_name = get_moon_name(moon_phase)
    print(Colors.GRAY + moon_emoji + " " + moon_name + Colors.RESET)
    start, end = get_month_range(year, month, tz)
    holidays = {}
    events = {}
    calendar_errors = []  # NUEVO: Lista para acumular errores
    # Diccionario para asignar emojis/colores segun el nombre del calendario
    TYPE_INDICATORS = {
        "work": Colors.YELLOW + "\U0001F4BC" + Colors.RESET,
        "trabajo": Colors.YELLOW + "\U0001F4BC" + Colors.RESET,
        "personal": Colors.GREEN + "\U0001F3E0" + Colors.RESET,
        "holidays": Colors.RED + "\U0001F389" + Colors.RESET,
        "feriados": Colors.RED + "\U0001F389" + Colors.RESET,
        "extra": Colors.CYAN + "\u2728" + Colors.RESET,
        "extras": Colors.CYAN + "\u2728" + Colors.RESET
    }
    # Procesar calendarios principales
    for key, url in config["calendars"].items():
        if key == "extra_cals":
            continue
        indicator = TYPE_INDICATORS.get(key.lower(), Colors.GRAY + "\U0001F4C5" + Colors.RESET)
        ev, error = collect_events(url, start, end, tz, cal_type=indicator, cal_name=key)
        if error:
            calendar_errors.append(error)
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
            for i, url in enumerate(extra_urls, 1):
                ev, error = collect_events(url, start, end, tz,
                                           cal_type=TYPE_INDICATORS.get("extra"),
                                           cal_name="extra_cals #" + str(i))
                if error:
                    calendar_errors.append(error)
                for d, items in ev.items():
                    events.setdefault(d, []).extend(items)
    # NUEVO: Mostrar resumen de errores de calendarios ANTES del calendario
    if calendar_errors:
        print("\n" + Colors.BOLD + Colors.RED + "\u26A0\uFE0F  Problemas con calendarios (" + str(len(calendar_errors)) + "):" + Colors.RESET)
        for i, err in enumerate(calendar_errors, 1):
            print("  " + Colors.RED + str(i) + "." + Colors.RESET + " " + err)
        print("\n" + Colors.GRAY + "\U0001F4A1 Tip: Revisa tu config.ini en " + CONFIG_PATH + Colors.RESET)
        print(Colors.GRAY + "   Para obtener links ICS compatibles:" + Colors.RESET)
        print(Colors.GRAY + "   - Google Calendar: Configuracion -> Integrar calendario -> URL publica iCal" + Colors.RESET)
        print(Colors.GRAY + "   - Outlook: Compartir -> Publicar calendario -> Enlaces ICS" + Colors.RESET)
        print(Colors.GRAY + "   - Zoho Calendar: Configuracion -> Exportar -> Formato iCal" + Colors.RESET)
    # Cuenta regresiva al proximo feriado
    next_holiday = None
    for d in sorted(holidays.keys()):
        if d >= today:
            next_holiday = d
            break
    if next_holiday:
        days_until = (next_holiday - today).days
        if days_until == 0:
            print("\n" + Colors.RED + Colors.BOLD + "\U0001F389 Hoy es feriado!" + Colors.RESET)
        else:
            print("\n" + Colors.GRAY + "Proximo feriado: " + next_holiday.strftime('%d/%m') + " (" + str(days_until) + " dias)" + Colors.RESET)
    # Deduplicar eventos que aparecen en múltiples calendarios
    events = deduplicate_events(events)
    render_calendar(year, month, events, holidays)
    # Renderizado de eventos separado (Hoy vs Proximos)
    print("\n" + Colors.BOLD + "Eventos proximos:" + Colors.RESET)
    # 1. Eventos de HOY
    today_events = events.get(today, [])
    if today_events:
        today_events.sort(key=lambda x: x[0])
        now_time = now.strftime("%H:%M")
        for sort_key, time_str, summary, indicator in today_events:
            # Determinar si el evento ya pasó (comparar horas como strings HH:MM)
            is_past = False
            if time_str != "Todo el dia":
                is_past = sort_key < now_time
                if is_past:
                    # Evento pasado: grisáceo con checkmark
                    time_display = Colors.GRAY + time_str + Colors.RESET
                    print("  " + Colors.GRAY + "✓ Hoy" + Colors.RESET + " " + time_display + " " + indicator + " " + Colors.GRAY + summary + Colors.RESET)
                else:
                    # Evento futuro de hoy: formato original
                    time_display = Colors.BOLD + time_str + Colors.RESET
                    print("  " + Colors.GREEN + "Hoy" + Colors.RESET + " " + time_display + " " + indicator + " " + summary)
            else:
                # Eventos de todo el día se muestran siempre como futuros (o neutros)
                time_display = Colors.GRAY + "Todo el dia" + Colors.RESET
                print("  " + Colors.GREEN + "Hoy" + Colors.RESET + " " + time_display + " " + indicator + " " + summary)
    else:
        print("  " + Colors.GRAY + "No hay eventos para hoy." + Colors.RESET)
    # Separador visual
    print("\n" + Colors.GRAY + "\u2500" * 45 + " Proximos dias " + "\u2500" * 45 + Colors.RESET)
    # 2. Eventos FUTUROS
    displayed = 0
    for d in sorted(events):
        if d > today and displayed < 10:
            day_events = events[d]
            day_events.sort(key=lambda x: x[0])
            for sort_key, time_str, summary, indicator in day_events:
                day_name_short = calendar.day_name[d.weekday()][:3]
                if time_str != "Todo el dia":
                    time_display = Colors.BOLD + time_str + Colors.RESET
                else:
                    time_display = Colors.GRAY + "Todo el dia" + Colors.RESET
                print("  " + Colors.CYAN + day_name_short + " " + d.strftime('%d/%m') + Colors.RESET + " " + time_display + " " + indicator + " " + summary)
            displayed += 1
    # Clima
    if config.getboolean("weather", "enabled", fallback=True):
        weather = fetch_weather_today(config)
        if weather:
            emoji = get_weather_emoji(weather['code'])
            desc = get_weather_description(weather['code'])
            print("\n" + Colors.BOLD + "Clima hoy:" + Colors.RESET + " " + emoji + " " + desc)
            temp_str = "  Actual: " + Colors.YELLOW + "{:.1f}".format(weather['temp']) + "\u00B0C" + Colors.RESET
            print(temp_str, end="")
            if weather.get('temp_min') is not None and weather.get('temp_max') is not None:
                print("  |  Min: " + Colors.BLUE + "{:.1f}".format(weather['temp_min']) + "\u00B0C" + Colors.RESET
                      + "  Max: " + Colors.RED + "{:.1f}".format(weather['temp_max']) + "\u00B0C" + Colors.RESET)
            else:
                print()
            print("  Viento: " + "{:.1f}".format(weather['wind']) + " km/h")
            if weather.get('sunrise') and weather.get('sunset'):
                sunrise = weather['sunrise'].split('T')[1] if 'T' in weather['sunrise'] else weather['sunrise']
                sunset = weather['sunset'].split('T')[1] if 'T' in weather['sunset'] else weather['sunset']
                print("  \U0001F305 Amanecer: " + Colors.YELLOW + sunrise + Colors.RESET + "  |  \U0001F307 Atardecer: " + Colors.MAGENTA + sunset + Colors.RESET)
    # Finanzas
    if config.getboolean("financial", "enabled", fallback=True):
        fin_data = fetch_financial_data()
        if fin_data:
            print("\n" + Colors.BOLD + "Indicadores financieros:" + Colors.RESET)
            if fin_data.get('USD'):
                print("  \U0001F4B5 USD: " + Colors.GREEN + "${:,.2f}".format(fin_data['USD']) + Colors.RESET, end="")
            if fin_data.get('UF'):
                print("  |  \U0001F3E0 UF: " + Colors.YELLOW + "${:,.2f}".format(fin_data['UF']) + Colors.RESET, end="")
            if fin_data.get('UTM'):
                print("  |  \U0001F4CA UTM: " + Colors.CYAN + "${:,.0f}".format(fin_data['UTM']) + Colors.RESET)
            else:
                print()
            if fin_data.get('BRL'):
                print("  \U0001F1E7\U0001F1F7 BRL: " + Colors.GREEN + "R$ 1 = ${:,.2f} CLP".format(fin_data['BRL']) + Colors.RESET, end="")
            if fin_data.get('BTC'):
                print("  |  \u20BF BTC: " + Colors.MAGENTA + "${:,.0f}".format(fin_data['BTC']) + Colors.RESET, end="")
            if fin_data.get('BCH'):
                print("  |  \U0001FA99 BCH: " + Colors.YELLOW + "${:,.0f}".format(fin_data['BCH']) + Colors.RESET)
            else:
                print()
    # Tareas
    tasks = parse_todo_file(config)
    if tasks:
        stats = get_task_stats(tasks)
        print("\n" + Colors.BOLD + "Tareas pendientes:" + Colors.RESET + " " + Colors.GRAY + "(" + str(stats['total']) + " total)" + Colors.RESET)
        if stats['overdue'] > 0:
            suffix = "" if stats['overdue'] == 1 else "s"
            print("  " + Colors.RED + "\u26A0\uFE0F  " + str(stats['overdue']) + " vencida" + suffix + Colors.RESET)
        if stats['today'] > 0:
            print("  " + Colors.GREEN + "\u2713 " + str(stats['today']) + " para hoy" + Colors.RESET)
        print()
        for i, t in enumerate(tasks, 1):
            task_text = t['text']
            task_date = t['date']
            priority = t['priority']
            if task_date and task_date < today:
                color = Colors.RED
                prefix = "\u26A0\uFE0F "
            elif task_date and task_date == today:
                color = Colors.GREEN
                prefix = "\u2713 "
            else:
                color = Colors.YELLOW
                prefix = "\u2022 "
            if priority:
                priority_str = Colors.MAGENTA + "(" + priority + ")" + Colors.RESET + " "
            else:
                priority_str = ""
            print("  " + color + prefix + Colors.RESET + priority_str + task_text)
    # Cita del dia
    if config.getboolean("quotes", "enabled", fallback=True):
        quote = get_random_quote(config)
        if quote:
            print("\n" + Colors.BOLD + "\U0001F4AD Cita del dia:" + Colors.RESET)
            print("  " + Colors.GRAY + quote + Colors.RESET)
    print()

if __name__ == "__main__":
    main()