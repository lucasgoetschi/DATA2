import os
import sys
import pandas as pd
import warnings
from typing import Optional, Any
from datetime import datetime
from influxdb_client.client.warnings import MissingPivotFunction

warnings.simplefilter("ignore", MissingPivotFunction)

sys.stdout.reconfigure(encoding='utf-8')

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.config import INFLUX_ROOMS, PATH_RAW, get_timespan
from influxdb_toolkit import InfluxDBClientFactory


def fetch_rooms_universal() -> None:
    """
    Extrahiert Raumklima-Daten (Temperatur & Luftfeuchtigkeit) aus der Fieldtest InfluxDB.
    
    Diese Funktion verbindet sich mit der lcm-fieldtest InfluxDB-Instanz und lädt
    Temperatur- und Feuchtigkeitsdaten von allen roomClimate-Sensoren für den
    konfigurierten Zeitraum. Die Daten werden aggregiert (2-Stunden-Intervall,
    Mittelwert) und per Pivot-Transformation in breites Format gebracht.
    
    Input:
        Keine direkten Parameter. Die Funktion bezieht Konfiguration aus:
        - src.config.get_timespan() -> (datetime, datetime)
            Liefert Start- und End-Zeitpunkt der Datenabfrage
        - src.config.INFLUX_ROOMS -> Dict[str, Any]
            Verbindungsparameter für InfluxDB (URL, Token, Org)
            Hinweis: Bucket wird in der Flux-Query hardcoded als "lcm-fieldtest"
        - src.config.PATH_RAW -> str
            Zielverzeichnis für die Ausgabedatei
    
    Output:
        Keine Rückgabe (None). Erstellt folgende Dateien:
        - {PATH_RAW}/rooms_raw.csv
            Spalten: _time, device_id_project, temperature_degrC_abs,
                     humidity_perc_abs, weitere Metadaten
            Format: CSV mit Header, ohne Index
    
    Raises:
        AttributeError: Falls der interne InfluxDB-Client nicht gefunden werden kann
        Exception: Bei Verbindungsfehlern oder ungültiger Konfiguration
    
    Side Effects:
        - Erstellt Verzeichnis PATH_RAW falls nicht vorhanden
        - Schreibt Statusmeldungen auf stdout
        - Speichert CSV-Datei im Dateisystem
        - Verwendet direkten Client-Zugriff (umgeht Toolkit-Wrapper)
    
    Notes:
        - Filter: device_id_project =~ /roomClimate/
        - Aggregation: 2-Stunden-Fenster (aggregateWindow every: 2h)
        - Verwendet Flux pivot() für breites Format (Temp & Humidity nebeneinander)
        - Direkter query_api().query_data_frame() Aufruf statt Toolkit-Methoden
    
    Example:
        >>> fetch_rooms_universal()
        ============================================================
        PHASE 1: LOAD - ROOMS (Quelle: Fieldtest)
        ============================================================
        -> [1/3] Verbinde zu InfluxDB (Rooms/Fieldtest)...
        -> [2/3] Abfrage läuft für Bucket 'lcm-fieldtest'...
        -> [3/3] Verarbeite Daten in Python...
        
        ✅ [ERFOLG] Rooms-Daten extrahiert.
        ℹ️  Statistik: 15840 Zeilen, 25 Sensoren geladen.
    """
    # Zeitraum aus Konfiguration laden und in ISO-Format konvertieren
    start: datetime
    ende: datetime
    start, ende = get_timespan()
    start_iso: str = start.strftime('%Y-%m-%dT%H:%M:%SZ')
    stop_iso: str = ende.strftime('%Y-%m-%dT%H:%M:%SZ')

    # Ausgabeverzeichnis sicherstellen
    if not os.path.exists(PATH_RAW):
        os.makedirs(PATH_RAW, exist_ok=True)

    # Konsolen-Header
    print("\n" + "="*60)
    print("PHASE 1: LOAD - ROOMS (Quelle: Fieldtest)")
    print("="*60)

    # Flux-Query mit roomClimate-Filter, 2h-Aggregation und Pivot
    flux_query: str = f'''
    from(bucket: "lcm-fieldtest")
      |> range(start: {start_iso}, stop: {stop_iso})
      |> filter(fn: (r) => r["_measurement"] == "ttn_data")
      |> filter(fn: (r) => r["device_id_project"] =~ /roomClimate/)
      |> filter(fn: (r) => r["_field"] == "temperature_degrC_abs" or r["_field"] == "humidity_perc_abs")
      |> aggregateWindow(every: 2h, fn: mean, createEmpty: false)
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
    '''

    try:
        print("-> [1/3] Verbinde zu InfluxDB (Rooms/Fieldtest)...")
        wrapper: Any = InfluxDBClientFactory.get_client(config=INFLUX_ROOMS)
        
        # Interner Client-Zugriff (Wrapper-Umgehung für direkten Flux-Query)
        potential_clients: list[str] = ['client', '_client', 'influx_client', 'api_client']
        internal_client: Optional[Any] = next(
            (getattr(wrapper, attr) for attr in potential_clients if hasattr(wrapper, attr)), 
            None
        )

        if not internal_client:
            raise AttributeError("Konnte Influx-Client nicht im Wrapper finden.")

        print("-> [2/3] Abfrage läuft für Bucket 'lcm-fieldtest'...")
        df_raw: Any = internal_client.query_api().query_data_frame(flux_query)

        # Falls InfluxDB mehrere Tabellen zurückgibt, zusammenführen
        df: pd.DataFrame
        if isinstance(df_raw, list):
            df = pd.concat(df_raw, ignore_index=True)
        else:
            df = df_raw

        if df is not None and not df.empty:
            print("-> [3/3] Verarbeite Daten in Python...")
            
            # CSV-Export
            output_file: str = os.path.join(PATH_RAW, "rooms_raw.csv")
            df.to_csv(output_file, index=False)
            
            # Erfolgsstatistik
            _print_success_summary(df, output_file)
        else:
            print("⚠️  [WARNUNG] Keine Daten gefunden.")
            print("    Mögliche Ursachen: VPN inaktiv, falscher Zeitraum, DB nicht erreichbar")

    except Exception as e:
        print(f"\n❌ [FEHLER] Rooms-Extraktion fehlgeschlagen:")
        print(f"   [{type(e).__name__}]: {e}")


def _print_success_summary(df: pd.DataFrame, output_file: str) -> None:
    """
    Gibt eine formatierte Erfolgsmeldung mit Statistiken aus.
    
    Args:
        df: Geladener DataFrame mit den Raumklimadaten
        output_file: Pfad zur gespeicherten CSV-Datei
    
    Returns:
        None
    """
    print(f"\n✅ [ERFOLG] Rooms-Daten extrahiert.")
    print(f"ℹ️  Statistik:")
    print(f"    - Zeilen: {len(df)}")
    
    # Zeit-Spalte flexibel finden
    if '_time' in df.columns:
        print(f"    - Zeitraum: {df['_time'].min()} bis {df['_time'].max()}")
    elif 'time' in df.columns:
        print(f"    - Zeitraum: {df['time'].min()} bis {df['time'].max()}")
    
    # Sensor-Anzahl
    if 'device_id_project' in df.columns:
        unique_sensors: int = df['device_id_project'].nunique()
        print(f"    - Anzahl Sensoren: {unique_sensors}")
    
    # Temperaturstatistiken
    if 'temperature_degrC_abs' in df.columns:
        temp_min: float = df['temperature_degrC_abs'].min()
        temp_max: float = df['temperature_degrC_abs'].max()
        temp_mean: float = df['temperature_degrC_abs'].mean()
        print(f"    - Temperaturbereich: {temp_min:.1f}°C - {temp_max:.1f}°C (Ø {temp_mean:.1f}°C)")
    
    # Feuchtigkeitsstatistiken
    if 'humidity_perc_abs' in df.columns:
        hum_min: float = df['humidity_perc_abs'].min()
        hum_max: float = df['humidity_perc_abs'].max()
        hum_mean: float = df['humidity_perc_abs'].mean()
        print(f"    - Luftfeuchtigkeitsbereich: {hum_min:.1f}% - {hum_max:.1f}% (Ø {hum_mean:.1f}%)")
    
    print(f"    - Datei: {output_file}")
    
    # Tabellenvorschau
    print("\n" + "="*60)
    print("VORSCHAU DER GELADENEN DATEN (erste 5 Zeilen)")
    print("="*60)
    pd.set_option('display.width', 120)
    pd.set_option('display.max_columns', None)
    pd.set_option('display.max_colwidth', 30)
    
    # Nur relevante Spalten anzeigen
    display_cols: list[str] = ['_time', 'device_id_project', 'temperature_degrC_abs', 'humidity_perc_abs']
    available_cols: list[str] = [col for col in display_cols if col in df.columns]
    
    print(df[available_cols].head(5).to_string(index=False))
    
    # Sensor-Übersicht
    if 'device_id_project' in df.columns:
        print("\n" + "="*60)
        print("SENSOR-ÜBERSICHT (Top 10 nach Datenmenge)")
        print("="*60)
        sensor_counts = df['device_id_project'].value_counts().head(10)
        print(f"\n{'Sensor':<50} {'Messungen':>10}")
        print("-" * 61)
        for sensor, count in sensor_counts.items():
            print(f"{sensor:<50} {count:>10}")
    
    print("="*60 + "\n")


if __name__ == "__main__":
    fetch_rooms_universal()