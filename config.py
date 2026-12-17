"""Settings: config.ini (optional) overridden by UTANGPAL_* environment variables."""
import configparser, os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_cp = configparser.ConfigParser()
_cp.read(os.path.join(BASE_DIR, "config.ini"), encoding="utf-8")


def get(section, key, default="", env=None):
    env = env or f"UTANGPAL_{section}_{key}".upper()
    if env in os.environ:
        return os.environ[env].strip()
    return _cp.get(section, key, fallback=default).strip()


def num(section, key, default):
    try:
        return float(get(section, key, str(default)))
    except ValueError:
        return float(default)


def flag(section, key, default=True):
    return get(section, key, "true" if default else "false").lower() not in ("false", "0", "no", "off")


HOST = get("server", "host", "0.0.0.0")
PORT = int(num("server", "port", 5000))
MONTHLY_RATE = num("app", "monthly_rate", 5)
REMIND_DAYS = int(num("app", "remind_days", 3))
ENGINE_ENABLED = flag("app", "engine_enabled", True)
TIMEZONE = get("app", "timezone", "Asia/Manila")
MAIL_USER = get("mail", "user")
MAIL_APP_PASSWORD = get("mail", "app_password")
DB_HOST = get("database", "host", "127.0.0.1")
DB_PORT = int(num("database", "port", 3306))
DB_USER = get("database", "user", "root")
DB_PASSWORD = get("database", "password")
DB_NAME = get("database", "name", "utangpalweb_db")
