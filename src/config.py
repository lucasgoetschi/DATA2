# src/config.py
import os
from datetime import datetime
import pytz

# --- ZEITRAUM STEUERUNG (Zentral) ---
START_DATE = datetime(2025, 9, 1, 0, 0, 0)
END_DATE   = datetime(2026, 3, 31, 23, 59, 59)

def get_timespan():
    return (START_DATE.replace(tzinfo=pytz.UTC), 
            END_DATE.replace(tzinfo=pytz.UTC))

# --- INFLUX VERBINDUNGEN ---

# Basis für HSLU Server (Quelle 1 & 2)
HSLU_BASE = {
    "url": "https://influxdbv2.mdb.ige-hslu.io:443",
    "token": "LS0hsn7MtJdk6O-YD6H2P6I-YjB4cWrNek7AavKl2Y0wttKqG-mBAXZhmQI_a9hKO4jkleNpXPSDtZktOjTTRA==",
    "org": "hslu_ige"
}

# Quelle 1: Wohnräume
INFLUX_ROOMS = {**HSLU_BASE, "bucket": "lcm-fieldtest"}

# Quelle 2: Vorlauf (NEU: Legionellen Bucket)
INFLUX_VORLAUF = {**HSLU_BASE, "bucket": "lcm-kwh-legionellen"}

# Basis für dclab.ch Server (Quelle 3 & 4)
DCLAB_BASE = {
    "url": "https://influxdb-g4.intra.dclab.ch",
    "token": "8AcXKHPcXaVYqAUwiwcBJRvboJd-EssJBnVXsqiql5A7VY-6hiyVJCBT_USuB1L0zLjo97xnugPAGI0Zra8UGA==",
    "org": "504411bce1c285af"
}

INFLUX_METEO = {**DCLAB_BASE, "bucket": "meteoSwiss"}
INFLUX_TTN_EXT = {**DCLAB_BASE, "bucket": "mdb-ttn"}
INFLUX_GEE_LIVE = {**DCLAB_BASE, "bucket": "GEE-Live"}

# --- PFADE ---
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH_RAW = os.path.join(BASE_DIR, "data", "raw")
PATH_DASHBOARD = os.path.join(BASE_DIR, "data", "dashboard", "visualisierung_final.csv")