import os
import sys
import pandas as pd
import warnings
from typing import Optional
from datetime import datetime
from influxdb_client.client.warnings import MissingPivotFunction

warnings.simplefilter("ignore", MissingPivotFunction)

sys.stdout.reconfigure(encoding='utf-8')

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.config import INFLUX_METEO, PATH_RAW, get_timespan
from influxdb_toolkit import InfluxDBClientFactory


def fetch_meteo_luzern() -> None:
    """
    Extrahiert Außentemperatur-Daten von MeteoSwiss für Luzern.
    
    Diese Funktion verbindet sich mit der MeteoSwiss InfluxDB-Instanz und lädt
    Außentemperaturdaten (Sensor: tre200s0) für den konfigurierten Zeitraum.
    Die Daten werden aggregiert (10-Minuten-Intervall, Mittelwert) und nach
    dem spezifischen Sensor gefiltert, falls mehrere vorhanden sind.
    
    Input:
        Keine direkten Parameter. Die Funktion bezieht Konfiguration aus:
        - src.config.get_timespan() -> (datetime, datetime)
            Liefert Start- und End-Zeitpunkt der Datenabfrage
        - src.config.INFLUX_METEO -> Dict[str, Any]
            Verbindungsparameter für InfluxDB (URL, Token, Org, Bucket)
        - src.config.PATH_RAW -> str
            Zielverzeichnis für die Ausgabedatei
    
    Output:
        Keine Rückgabe (None). Erstellt folgende Dateien:
        - {PATH_RAW}/meteo_raw.csv
            Spalten: _time (timestamp), tre200s0 (float - Außentemperatur in °C)
            Format: CSV mit Header, Index optional je nach Datenstruktur
    
    Raises:
        Exception: Bei Verbindungsfehlern oder ungültiger Konfiguration
    
    Side Effects:
        - Erstellt Verzeichnis PATH_RAW falls nicht vorhanden
        - Schreibt Statusmeldungen auf stdout
        - Speichert CSV-Datei im Dateisystem
        - Filtert Daten nach Sensor 'tre200s0' in Python
    
    Notes:
        - Sensor 'tre200s0' = Lufttemperatur 2m über Grund (10min Mittelwert)
        - Falls die InfluxDB mehrere Sensoren zurückgibt, erfolgt Python-seitige Filterung
    
    Example:
        >>> fetch_meteo_luzern()
        ============================================================
        PHASE 1: LOAD - METEOSWISS LUZERN (Quelle 1)
        ============================================================
        -> [1/4] Verbinde zu InfluxDB (MeteoSwiss)...
        -> [2/4] Abfrage Measurement 'LUZ'...
        -> [3/4] Filtere Sensor 'tre200s0'...
        -> [4/4] Verarbeite Daten in Python...
        
        ✅ [ERFOLG] MeteoSwiss Luzern-Daten extrahiert.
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
    print("PHASE 1: LOAD - METEOSWISS LUZERN (Quelle 1)")
    print("="*60)

    try:
        print("-> [1/4] Verbinde zu InfluxDB (MeteoSwiss)...")
        with InfluxDBClientFactory.get_client(config=INFLUX_METEO) as client:
            
            print("-> [2/4] Abfrage Measurement 'LUZ'...")
            df: Optional[pd.DataFrame] = client.get_timeseries(
                measurement="LUZ", 
                fields=["value"],
                start=start,
                end=ende,
                interval="10m",
                aggregation="mean"
            )
            
            if df is not None and not df.empty:
                print("-> [3/4] Filtere Sensor 'tre200s0'...")
                
                # Falls mehrere Sensoren geladen wurden, in Python nach 'tre200s0' filtern
                if 'sensor' in df.columns:
                    rows_before: int = len(df)
                    df = df[df['sensor'] == 'tre200s0'].copy()
                    rows_after: int = len(df)
                    print(f"    Filter: {rows_before} → {rows_after} Zeilen (tre200s0 only)")
                
                print("-> [4/4] Verarbeite Daten in Python...")
                
                # Spalte umbenennen für konsistente Namenskonvention
                df.rename(columns={'value': 'tre200s0'}, inplace=True)
                
                # CSV-Export (mit Index falls _time im Index liegt)
                output_file: str = os.path.join(PATH_RAW, "meteo_raw.csv")
                df.to_csv(output_file, index=True)
                
                # Erfolgsstatistik
                _print_success_summary(df, output_file)
            else:
                print("⚠️  [WARNUNG] Keine MeteoSwiss Daten empfangen.")
                print("    Mögliche Ursachen: VPN inaktiv, falscher Zeitraum, DB nicht erreichbar")

    except Exception as e:
        print(f"\n❌ [FEHLER] MeteoSwiss Extraktion fehlgeschlagen:")
        print(f"   [{type(e).__name__}]: {e}")


def _print_success_summary(df: pd.DataFrame, output_file: str) -> None:
    """
    Gibt eine formatierte Erfolgsmeldung mit Statistiken aus.
    
    Args:
        df: Geladener DataFrame mit den Außentemperaturdaten
        output_file: Pfad zur gespeicherten CSV-Datei
    
    Returns:
        None
    """
    print(f"\n✅ [ERFOLG] MeteoSwiss Luzern-Daten extrahiert.")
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
    
    if 'tre200s0' in df.columns:
        temp_min: float = df['tre200s0'].min()
        temp_max: float = df['tre200s0'].max()
        temp_mean: float = df['tre200s0'].mean()
        print(f"    - Außentemperaturbereich: {temp_min:.1f}°C - {temp_max:.1f}°C (Ø {temp_mean:.1f}°C)")
    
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
    fetch_meteo_luzern()