import os
import sys
import pandas as pd
import warnings
from typing import Optional, Tuple
from datetime import datetime
from influxdb_client.client.warnings import MissingPivotFunction

warnings.simplefilter("ignore", MissingPivotFunction)

sys.stdout.reconfigure(encoding='utf-8')

try:
    current_dir: str = os.path.dirname(os.path.abspath(__file__))
    root_path: str = os.path.abspath(os.path.join(current_dir, '..'))
    if root_path not in sys.path:
        sys.path.append(root_path)
except Exception as e:
    print(f"Pfad-Fehler: {e}")

from src.config import INFLUX_GEE_LIVE, PATH_RAW, get_timespan
from influxdb_toolkit import InfluxDBClientFactory


def fetch_geelive_vorlauf() -> None:
    """
    Extrahiert Vorlauftemperatur-Daten aus der GEE-Live InfluxDB.
    
    Diese Funktion verbindet sich mit der GEE-Live InfluxDB-Instanz und lädt
    Vorlauftemperaturdaten (flow_temp) für den konfigurierten Zeitraum.
    Die Daten werden aggregiert (10-Minuten-Intervall, Mittelwert) und als
    CSV-Datei gespeichert.
    
    Input:
        Keine direkten Parameter. Die Funktion bezieht Konfiguration aus:
        - src.config.get_timespan() -> (datetime, datetime)
            Liefert Start- und End-Zeitpunkt der Datenabfrage
        - src.config.INFLUX_GEE_LIVE -> Dict[str, Any]
            Verbindungsparameter für InfluxDB (URL, Token, Org, Bucket)
        - src.config.PATH_RAW -> str
            Zielverzeichnis für die Ausgabedatei
    
    Output:
        Keine Rückgabe (None). Erstellt folgende Dateien:
        - {PATH_RAW}/geelive_vorlauf_raw.csv
            Spalten: _time (timestamp), temp_vorlauf_geelive (float)
            Format: CSV mit Header, keine Index-Spalte
    
    Raises:
        Exception: Bei Verbindungsfehlern oder ungültiger Konfiguration
    
    Side Effects:
        - Erstellt Verzeichnis PATH_RAW falls nicht vorhanden
        - Schreibt Statusmeldungen auf stdout
        - Speichert CSV-Datei im Dateisystem
    
    Example:
        >>> fetch_geelive_vorlauf()
        ============================================================
        PHASE 1: LOAD - GEE-LIVE VORLAUF (Quelle 4)
        ============================================================
        -> [1/3] Verbinde zu InfluxDB (GEE-Live)...
        -> [2/3] Abfrage Measurement 'heating_data'...
        -> [3/3] Verarbeite Daten in Python...
        
        ✅ ERFOLG: GEE-Live Vorlauf-Daten extrahiert.
        ℹ️  Statistik: 8640 Zeilen gespeichert.
    """
    # Zeitraum aus Konfiguration laden
    start: datetime
    ende: datetime
    start, ende = get_timespan()
    
    # Ausgabeverzeichnis sicherstellen
    if not os.path.exists(PATH_RAW):
        os.makedirs(PATH_RAW, exist_ok=True)

    # Konsolen-Header
    print("\n" + "="*60)
    print("PHASE 1: LOAD - GEE-LIVE VORLAUF (Quelle 4)")
    print("="*60)

    try:
        print("-> [1/3] Verbinde zu InfluxDB (GEE-Live)...")
        with InfluxDBClientFactory.get_client(config=INFLUX_GEE_LIVE) as client:
            
            print("-> [2/3] Abfrage Measurement 'heating_data'...")
            df: Optional[pd.DataFrame] = client.get_timeseries(
                measurement="heating_data", 
                fields=["flow_temp"],
                start=start,
                end=ende,
                interval="10m",
                aggregation="mean"
            )
            
            if df is not None and not df.empty:
                print("-> [3/3] Verarbeite Daten in Python...")
                
                # Spalte umbenennen für konsistente Namenskonvention
                df.rename(columns={'flow_temp': 'temp_vorlauf_geelive'}, inplace=True)
                
                # CSV-Export (mit Index falls _time im Index liegt)
                output_file: str = os.path.join(PATH_RAW, "geelive_vorlauf_raw.csv")
                df.to_csv(output_file, index=True)
                
                # Erfolgsstatistik
                _print_success_summary(df, output_file)
            else:
                print("⚠️  [WARNUNG] Keine GEE-Live Daten empfangen.")
                print("    Mögliche Ursachen: VPN inaktiv, falscher Zeitraum, DB nicht erreichbar")

    except Exception as e:
        print(f"\n❌ [FEHLER] GEE-Live Extraktion fehlgeschlagen:")
        print(f"   [{type(e).__name__}]: {e}")


def _print_success_summary(df: pd.DataFrame, output_file: str) -> None:
    """
    Gibt eine formatierte Erfolgsmeldung mit Statistiken aus.
    
    Args:
        df: Geladener DataFrame mit den Vorlaufdaten
        output_file: Pfad zur gespeicherten CSV-Datei
    
    Returns:
        None
    """
    print(f"\n✅ [ERFOLG] GEE-Live Vorlauf-Daten extrahiert.")
    print(f"ℹ️  Statistik:")
    print(f"    - Zeilen: {len(df)}")
    
    # Zeit-Spalte flexibel finden (entweder im Index oder in Spalten)
    time_col: Optional[str] = None
    if '_time' in df.columns:
        time_col = '_time'
    elif 'time' in df.columns:
        time_col = 'time'
    elif df.index.name in ['_time', 'time'] or isinstance(df.index, pd.DatetimeIndex):
        print(f"    - Zeitraum: {df.index.min()} bis {df.index.max()}")
    
    if time_col:
        print(f"    - Zeitraum: {df[time_col].min()} bis {df[time_col].max()}")
    
    if 'temp_vorlauf_geelive' in df.columns:
        temp_min: float = df['temp_vorlauf_geelive'].min()
        temp_max: float = df['temp_vorlauf_geelive'].max()
        temp_mean: float = df['temp_vorlauf_geelive'].mean()
        print(f"    - Temperaturbereich: {temp_min:.1f}°C - {temp_max:.1f}°C (Ø {temp_mean:.1f}°C)")
    
    print(f"    - Datei: {output_file}")
    
    # Optional: Tabellenvorschau
    print("\n" + "="*60)
    print("VORSCHAU DER GELADENEN DATEN (erste 5 Zeilen)")
    print("="*60)
    pd.set_option('display.width', 100)
    pd.set_option('display.max_columns', None)
    print(df.head(5).to_string())
    print("="*60 + "\n")


if __name__ == "__main__":
    fetch_geelive_vorlauf()