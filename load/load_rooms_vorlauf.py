import os
import sys
import pandas as pd
import warnings
from typing import Optional, Any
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

from src.config import INFLUX_ROOMS, PATH_RAW, get_timespan
from influxdb_toolkit import InfluxDBClientFactory


def fetch_vorlauf_data() -> None:
    """
    Extrahiert Vorlauftemperatur-Daten aus der KWH-Legionellen InfluxDB.
    
    Diese Funktion verbindet sich mit der lcm-kwh-legionellen InfluxDB-Instanz
    und lädt Vorlauftemperaturdaten von Warmwassersensoren für den konfigurierten
    Zeitraum. Die Abfrage erfolgt per Flux-Query mit Device-Filter und Pivot-
    Transformation. Beide Temperaturfelder (temperature_degrC_abs und 
    temperature_ext_degrC_abs) werden geladen.
    
    Input:
        Keine direkten Parameter. Die Funktion bezieht Konfiguration aus:
        - src.config.get_timespan() -> (datetime, datetime)
            Liefert Start- und End-Zeitpunkt der Datenabfrage
        - src.config.INFLUX_ROOMS -> Dict[str, Any]
            Verbindungsparameter für InfluxDB (URL, Token, Org)
            Hinweis: Bucket wird in der Flux-Query hardcoded als "lcm-kwh-legionellen"
        - src.config.PATH_RAW -> str
            Zielverzeichnis für die Ausgabedatei
    
    Output:
        Keine Rückgabe (None). Erstellt folgende Dateien:
        - {PATH_RAW}/rooms_vorlauf_raw.csv
            Spalten: _time, device_id_project, device_id, temperature_degrC_abs,
                     temperature_ext_degrC_abs, weitere Metadaten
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
        - Filter: device_id_project =~ /Warmwasser/ OR device_id == "A840419DA1860D85"
        - Verwendet Flux pivot() für breites Format (beide Temperaturfelder nebeneinander)
        - Direkter query_api().query_data_frame() Aufruf statt Toolkit-Methoden
    
    Example:
        >>> fetch_vorlauf_data()
        ============================================================
        PHASE 1: LOAD - VORLAUF KWH04 (Quelle 2)
        ============================================================
        -> [1/3] Verbinde zu InfluxDB (KWH-Legionellen)...
        -> [2/3] Abfrage läuft für Bucket 'lcm-kwh-legionellen'...
        -> [3/3] Verarbeite Daten in Python...
        
        ✅ [ERFOLG] Vorlauf-Daten extrahiert (KWH04).
        ℹ️  Statistik: 8640 Zeilen gespeichert.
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
    print("PHASE 1: LOAD - VORLAUF KWH04 (Quelle 2)")
    print("="*60)

    # Flux-Query mit Device-Filter und Pivot
    flux_query: str = f'''
    from(bucket: "lcm-kwh-legionellen")
      |> range(start: {start_iso}, stop: {stop_iso})
      |> filter(fn: (r) => r["_measurement"] == "ttn_data")
      |> filter(fn: (r) => r["device_id_project"] =~ /Warmwasser/ or r["device_id"] == "A840419DA1860D85")
      |> filter(fn: (r) => r["_field"] == "temperature_degrC_abs" or r["_field"] == "temperature_ext_degrC_abs")
      |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
    '''

    try:
        print("-> [1/3] Verbinde zu InfluxDB (KWH-Legionellen)...")
        wrapper: Any = InfluxDBClientFactory.get_client(config=INFLUX_ROOMS)
        
        # Interner Client-Zugriff (Wrapper-Umgehung für direkten Flux-Query)
        potential_clients: list[str] = ['client', '_client', 'influx_client', 'api_client']
        internal_client: Optional[Any] = next(
            (getattr(wrapper, attr) for attr in potential_clients if hasattr(wrapper, attr)), 
            None
        )

        if not internal_client:
            raise AttributeError("Konnte Influx-Client nicht im Wrapper finden.")

        print("-> [2/3] Abfrage läuft für Bucket 'lcm-kwh-legionellen'...")
        df_raw: Any = internal_client.query_api().query_data_frame(flux_query)

        # Falls InfluxDB mehrere Tabellen zurückgibt, zusammenführen
        df: pd.DataFrame = pd.concat(df_raw) if isinstance(df_raw, list) else df_raw

        if df is not None and not df.empty:
            print("-> [3/3] Verarbeite Daten in Python...")
            
            # CSV-Export
            output_file: str = os.path.join(PATH_RAW, "rooms_vorlauf_raw.csv")
            df.to_csv(output_file, index=False)
            
            # Erfolgsstatistik
            _print_success_summary(df, output_file)
        else:
            print("⚠️  [WARNUNG] Keine Daten im Zeitraum gefunden.")
            print("    Mögliche Ursachen: VPN inaktiv, falscher Zeitraum, DB nicht erreichbar")

    except Exception as e:
        print(f"\n❌ [FEHLER] Vorlauf-Extraktion fehlgeschlagen:")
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
    print(f"\n✅ [ERFOLG] Vorlauf-Daten extrahiert (KWH04).")
    print(f"ℹ️  Statistik:")
    print(f"    - Zeilen: {len(df)}")
    
    # Zeit-Spalte flexibel finden
    time_col: Optional[str] = None
    if '_time' in df.columns:
        time_col = '_time'
        print(f"    - Zeitraum: {df[time_col].min()} bis {df[time_col].max()}")
    elif 'time' in df.columns:
        time_col = 'time'
        print(f"    - Zeitraum: {df[time_col].min()} bis {df[time_col].max()}")
    
    # Temperaturstatistiken für beide Felder
    if 'temperature_ext_degrC_abs' in df.columns:
        temp_min: float = df['temperature_ext_degrC_abs'].min()
        temp_max: float = df['temperature_ext_degrC_abs'].max()
        temp_mean: float = df['temperature_ext_degrC_abs'].mean()
        print(f"    - Vorlauftemperatur (ext): {temp_min:.1f}°C - {temp_max:.1f}°C (Ø {temp_mean:.1f}°C)")
    
    if 'temperature_degrC_abs' in df.columns:
        temp_min: float = df['temperature_degrC_abs'].min()
        temp_max: float = df['temperature_degrC_abs'].max()
        temp_mean: float = df['temperature_degrC_abs'].mean()
        print(f"    - Temperatur (standard): {temp_min:.1f}°C - {temp_max:.1f}°C (Ø {temp_mean:.1f}°C)")
    
    # Device-Info
    if 'device_id_project' in df.columns:
        unique_devices: int = df['device_id_project'].nunique()
        print(f"    - Anzahl Devices: {unique_devices}")
    
    print(f"    - Datei: {output_file}")
    
    # Tabellenvorschau
    print("\n" + "="*60)
    print("VORSCHAU DER GELADENEN DATEN (erste 5 Zeilen)")
    print("="*60)
    pd.set_option('display.width', 120)
    pd.set_option('display.max_columns', None)
    pd.set_option('display.max_colwidth', 30)
    
    # Nur relevante Spalten anzeigen
    display_cols: list[str] = ['_time', 'device_id_project', 'temperature_degrC_abs', 'temperature_ext_degrC_abs']
    available_cols: list[str] = [col for col in display_cols if col in df.columns]
    
    print(df[available_cols].head(5).to_string(index=False))
    print("="*60 + "\n")


if __name__ == "__main__":
    fetch_vorlauf_data()