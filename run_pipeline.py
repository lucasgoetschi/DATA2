import subprocess
import sys
import time
import os
import glob
import pandas as pd
import sys

sys.stdout.reconfigure(encoding='utf-8')

# ... rest des Skripts

def clean_old_data():
    """Löscht alte CSVs, damit keine Datenleichen in das neue Dashboard fließen."""
    print("--- Bereinige alte Datenrückstände ---")
    for pattern in ["data/raw/*.csv", "data/processed/*.csv"]:
        for f in glob.glob(pattern):
            try:
                os.remove(f)
            except: pass

def ensure_placeholder(filepath, columns):
    """Erstellt eine leere CSV mit Header, falls ein Bucket keine Daten liefert."""
    if not os.path.exists(filepath):
        print(f"  ! Hinweis: {filepath} fehlt. Erstelle Platzhalter...")
        df_empty = pd.DataFrame(columns=columns)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        df_empty.to_csv(filepath, index=False)

def run_script(script_path):
    """Führt ein Python-Skript aus."""
    print(f"\n>>> Starte: {script_path}...")
    try:
        subprocess.run([sys.executable, script_path], check=True)
        return True
    except subprocess.CalledProcessError:
        print(f"  ! Warnung: {script_path} fehlgeschlagen.")
        return False

def main():
    start_total = time.time()
    clean_old_data()

    # --- PHASE 1: LOAD (Extraktion) ---
    print("\n--- PHASE 1: DATEN LADEN (LOAD) ---")
    run_script("load/load_rooms.py")           # Quelle 1
    run_script("load/load_rooms_vorlauf.py")   # Quelle 2 (Vorlauf KWH04)
    run_script("load/load_meteo.py")           # Quelle 3
    run_script("load/load_geelive.py")         # Quelle 4 (Innen)
    run_script("load/load_geelive_vorlauf.py") # Quelle 4 (Vorlauf)

    # Platzhalter für Raw-Daten sicherstellen
    ensure_placeholder("data/raw/rooms_raw.csv", ["_time", "device_id_project", "temperature_degrC_abs", "humidity_perc_abs"])
    ensure_placeholder("data/raw/rooms_vorlauf_raw.csv", ["_time", "device_id_project", "temperature_degrC_abs", "temperature_ext_degrC_abs"])
    ensure_placeholder("data/raw/meteo_raw.csv", ["_time", "tre200s0"])
    ensure_placeholder("data/raw/geelive_raw.csv", ["_time", "temp_geelive"])
    ensure_placeholder("data/raw/geelive_vorlauf_raw.csv", ["_time", "vorlauf_geelive"])

    # --- PHASE 2: TRANSFORM (Verarbeitung) ---
    print("\n--- PHASE 2: DATEN VERARBEITEN (TRANSFORM) ---")
    run_script("transform/proc_rooms.py")
    run_script("transform/proc_rooms_vorlauf.py")
    run_script("transform/proc_meteo.py")
    run_script("transform/proc_geelive.py")
    run_script("transform/proc_geelive_vorlauf.py")

    # Platzhalter für verarbeitete Daten sicherstellen
    ensure_placeholder("data/processed/rooms_median.csv", ["Zeitreihe", "temperature_degrC_abs", "humidity_perc_abs", "device_id_project"])
    ensure_placeholder("data/processed/rooms_vorlauf_median.csv", ["Zeitreihe", "temperature_degrC_abs", "device_id_project"])
    ensure_placeholder("data/processed/meteo_median.csv", ["Zeitreihe", "tre200s0"])
    ensure_placeholder("data/processed/geelive_median.csv", ["Zeitreihe", "temp_geelive"])
    ensure_placeholder("data/processed/geelive_vorlauf_median.csv", ["Zeitreihe", "vorlauf_geelive"])

    # --- PHASE 3: MERGE (Zusammenführung) ---
    print("\n--- PHASE 3: FINALE ZUSAMMENFÜHRUNG (MERGE) ---")
    run_script("transform/merge_final.py")

    duration = time.time() - start_total
    print(f"\n✅ Pipeline erfolgreich beendet in {duration:.2f}s.")

if __name__ == "__main__":
    main()