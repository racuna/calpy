# CalPy — Your Terminal Dashboard to Start your Day

A beautiful, feature-rich terminal calendar and daily dashboard for Python 3. It fetches iCalendar feeds, weather data, financial indicators, moon phases, todo.txt tasks, and random quotes — all rendered with ANSI colors directly in your terminal.

![Python](https://img.shields.io/badge/python-3.8+-blue.svg)
![License](https://img.shields.io/badge/license-MIT-green.svg)

## Features

- **Monthly Calendar** — ANSI-colored calendar with markers for today, events, and holidays
- **iCalendar Support** — Fetch and display events from multiple `.ics` feeds (Google Calendar, Nextcloud, etc.)
- **Weather** — Current conditions, min/max temps, wind speed, sunrise & sunset via [Open-Meteo](https://open-meteo.com) (no API key required)
- **Moon Phase** — Accurate lunar phase calculation with emoji icons
- **Financial Indicators** — Chilean economic data (UF, UTM, USD) via [findic.cl](https://findic.cl), crypto prices (BTC, BCH) via [CoinGecko](https://coingecko.com), and BRL exchange rate
- **Todo.txt Integration** — Reads and displays tasks from a `todo.txt` file, sorted by priority and due date, with overdue highlighting
- **Daily Quotes** — Random quotes from `.txt` files in your notes directory
- **Holiday Countdown** — Days until the next holiday from your holiday calendar

## Installation

### Requirements

- Python 3.8+
- `requests`
- `pytz`
- `icalendar`
- `python-dateutil`

```bash
pip install requests pytz icalendar python-dateutil
```

### Setup

1. Clone or download `cal.py`.
2. Create the configuration file at `~/.config/calpy/config.ini` (see [Configuration](#configuration)).
3. Run:

```bash
python cal.py
```

For convenience, add an alias to your shell profile:

```bash
alias calpy='python /path/to/cal.py'
```

## Configuration

Create `~/.config/calpy/config.ini` with the following structure:

```ini
[location]
latitude = -33.4489
longitude = -70.6693
timezone = America/Santiago

[calendars]
holidays = https://calendar.google.com/calendar/ical/.../basic.ics
personal = https://calendar.google.com/calendar/ical/.../basic.ics
work = https://calendar.google.com/calendar/ical/.../basic.ics
extra_cals = https://example.com/cal1.ics, https://example.com/cal2.ics

[weather]
enabled = true

[financial]
enabled = true

[notes]
directory = ~/Notes
include_todo = true
todo_file = todo.txt

[quotes]
enabled = true
```

### Section Details

#### `[location]`
| Key | Description | Example |
|-----|-------------|---------|
| `latitude` | Decimal latitude for weather | `-33.4489` |
| `longitude` | Decimal longitude for weather | `-70.6693` |
| `timezone` | IANA timezone name | `America/Santiago` |

#### `[calendars]`
| Key | Description |
|-----|-------------|
| `holidays` | iCal URL for national/regional holidays (marked in red) |
| `personal`, `work`, etc. | Any named calendar feeds (events marked in blue) |
| `extra_cals` | Comma-separated list of additional iCal URLs |

> To get a Google Calendar `.ics` URL, go to **Settings → Settings for my calendars → Integrate calendar → Secret address in iCal format**.

#### `[weather]`
| Key | Description |
|-----|-------------|
| `enabled` | Set to `true` to fetch weather data from Open-Meteo |

#### `[financial]`
| Key | Description |
|-----|-------------|
| `enabled` | Set to `true` to fetch Chilean indicators and crypto prices |

#### `[notes]`
| Key | Description | Default |
|-----|-------------|---------|
| `directory` | Path to your notes folder | `~/Notes` |
| `include_todo` | Enable todo.txt integration | `true` |
| `todo_file` | Name of the todo.txt file | `todo.txt` |

#### `[quotes]`
| Key | Description |
|-----|-------------|
| `enabled` | Set to `true` to display a random quote from `.txt` files in your notes directory |

### Todo.txt Format

Tasks are read from `todo.txt` in your notes directory following the [todo.txt format](https://github.com/todotxt/todo.txt):

```
(A) 2026-06-03 Call dentist @phone
(B) 2026-06-05 Submit quarterly report +Work
Buy groceries @errands
x 2026-06-02 2026-05-28 Completed task
```

- **Priority**: `(A)` through `(Z)` at the start of the line
- **Due date**: `YYYY-MM-DD` anywhere in the line (used for sorting and overdue detection)
- **Completed tasks**: Lines starting with `x ` are ignored
- **Projects**: `+ProjectName`
- **Contexts**: `@context`

### Quote Files

Place `.txt` files in your notes directory (excluding `todo.txt` and `.backup/`). Each non-empty, non-comment line (starting with `#`) is treated as a potential quote. One is chosen at random each run.

## Example Output

```
Buenos dias! Hoy es Friday 3 de July de 2026
Semana 27 · Dia 184 de 2026
Progreso del año: [████████████░░░░░░░░░░░░░]  50.4% (184/365 días)
🌗 Gibosa menguante
Próximo feriado: 21/06 (18 días)

      June 2026
Lu Ma Mi Ju Vi Sa Do
 1  2  3○ 4  5  6  7
 8  9 10 11 12 13 14
15 16 17 18 19 20 21*
22 23 24 25 26 27 28
29 30

Leyenda: ○ Hoy  • Evento  * Feriado

Eventos próximos:
  Mié 05/06: Team standup
  Vie 12/06: Doctor appointment

Clima hoy: 🌤️ Mayormente despejado
  Actual: 12.5°C  |  Min: 8.0°C  Max: 18.0°C
  Viento: 15.2 km/h
  🌅 Amanecer: 07:42  |  🌇 Atardecer: 17:53

Indicadores financieros:
  💵 USD: $920.50  |  🏠 UF: $38,250.00  |  📊 UTM: $65,000
  🇧🇷 BRL: R$ 1 = $170.50 CLP  |  ₿ BTC: $45,200,000  |  🪙 BCH: $125,000

Tareas pendientes: (4 total)
  ⚠️  1 vencida
  ✓ 1 para hoy

  ⚠️  (A) 2026-06-01 Submit tax form +Finances
  ✓   (B) 2026-06-03 Call dentist @phone
  •   Buy groceries @errands
  •   Read book +Personal

💭 Cita del día:
  "The best time to plant a tree was 20 years ago. The second best time is now."
```

## API Sources

| Data | Source | Auth Required |
|------|--------|---------------|
| Weather | [Open-Meteo](https://open-meteo.com) | No |
| Chilean Indicators (UF, UTM, USD) | [mindicador.cl](https://mindicador.cl) | No |
| Cryptocurrencies (BTC, BCH) | [CoinGecko](https://coingecko.com) | No |
| BRL Exchange Rate | [ExchangeRate-API](https://open.er-api.com) | No |

## Moon Phase Algorithm

The lunar phase is calculated using a known new moon reference date (January 6, 2000) and the synodic month duration of **29.53058867 days**. This provides accurate phase estimation without external APIs.

## License

MIT License — feel free to use, modify, and share.
