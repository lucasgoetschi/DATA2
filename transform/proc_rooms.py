import pandas as pd
import os
import sys
import numpy as np
from typing import List, Dict, Any
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8')

# Pfad-Fix
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from src.config import PATH_RAW


def process_rooms() -> None:
    """
    Transformiert Raumklima-Rohdaten zu bereinigten Tagesmedian-Werten.
    
    Diese Funktion lädt die Rohdaten aus der Load-Phase, erkennt automatisch
    Sensor-/Device-Gruppen, bereinigt Ausreißer (>3σ vom Median), berechnet
    Tagesmediane pro Sensor und speichert das Ergebnis für die finale Merge-Phase.
    Die Verarbeitung erfolgt layer-basiert (strukturerhaltend), d.h. jeder Sensor
    wird separat behandelt und alle Metadaten-Spalten bleiben erhalten.
    
    Input:
        Keine direkten Parameter. Die Funktion liest aus:
        - {PATH_RAW}/rooms_raw.csv
            Erwartet: Spalten '_time' oder 'time' (timestamp), 
                      'temperature_degrC_abs' (float), 'humidity_perc_abs' (float),
                      'device_id_project' oder 'device_id' (str), weitere Metadaten
    
    Output:
        Keine Rückgabe (None). Erstellt folgende Dateien:
        - data/processed/rooms_median.csv
            Spalten: Identisch zu rooms_raw.csv (strukturerhaltend)
            Format: Tagesmediane pro Sensor, CSV mit Header, ohne Index
    
    Raises:
        FileNotFoundError: Falls rooms_raw.csv nicht existiert
        KeyError: Falls Zeitspalte '_time' oder 'time' fehlt
        Exception: Bei anderen Verarbeitungsfehlern
    
    Side Effects:
        - Erstellt Verzeichnis data/processed falls nicht vorhanden
        - Schreibt Statusmeldungen auf stdout
        - Überschreibt existierende rooms_median.csv
    
    Processing Steps:
        1. Lade Rohdaten und erkenne Gruppierungsspalte (device_id_project/device_id)
        2. Pro Sensor/Device (Layer):
           a. Berechne Median und Standardabweichung für Temperatur
           b. Erkenne Ausreißer (>3σ Abweichung)
           c. Ersetze Ausreißer mit Median
           d. Berechne Tagesmedian (resample 'D') für Temp + Humidity
           e. Behalte alle Metadaten-Spalten (.first())
        3. Füge alle Layer zusammen
        4. Stelle Original-Spaltenreihenfolge wieder her
        5. Speichere konsolidierte Daten
    
    Notes:
        - Ausreißer-Kriterium: |Wert - Median| > 3 × Standardabweichung
        - Layer-basierte Verarbeitung: Strukturerhaltend, alle Spalten bleiben
        - Zeitspalten-Format: 'mixed' für robustes Parsing (UTC)
        - Aggregation: Temperatur/Humidity → median, Metadaten → first
    
    Example:
        >>> process_rooms()
        ============================================================
        PHASE 2: TRANSFORM - ROOMS (Quelle: Fieldtest)
        ============================================================
        -> [1/4] Lade Rohdaten...
        -> [2/4] Analysiere Datenstruktur...
        -> [3/4] Verarbeite Layer-basiert (strukturerhaltend)...
            ℹ️  roomClimate_Sensor_01: 5 Ausreißer korrigiert
        -> [4/4] Speichere transformierte Daten...
        
        ✅ [ERFOLG] Rooms-Daten transformiert (strukturerhaltend).
    """
    # Pfade definieren
    input_file: str = os.path.join(PATH_RAW, "rooms_raw.csv")
    output_dir: str = os.path.join("data", "processed")
    output_file: str = os.path.join(output_dir, "rooms_median.csv")

    # Konsolen-Header
    print("\n" + "="*60)
    print("PHASE 2: TRANSFORM - ROOMS (Quelle: Fieldtest)")
    print("="*60)

    try:
        print("-> [1/4] Lade Rohdaten...")
        df: pd.DataFrame = pd.read_csv(input_file)
        
        rows_loaded: int = len(df)
        print(f"    ℹ️  {rows_loaded} Zeilen geladen")
        
        print("-> [2/4] Analysiere Datenstruktur...")
        # Zeitspalte identifizieren
        time_col: str
        if '_time' in df.columns:
            time_col = '_time'
        elif 'time' in df.columns:
            time_col = 'time'
        else:
            raise KeyError(f"Zeitspalte nicht gefunden. Vorhanden: {df.columns.tolist()}")
        
        # Robust parsen (format='mixed' für unregelmäßige Influx-Zeitstempel)
        df[time_col] = pd.to_datetime(df[time_col], format='mixed', utc=True)
        
        # Gruppierungsspalte bestimmen
        group_col: str
        if 'device_id_project' in df.columns:
            group_col = 'device_id_project'
        elif 'device_id' in df.columns:
            group_col = 'device_id'
        else:
            raise KeyError("Keine Gruppierungsspalte (device_id_project/device_id) gefunden")
        
        num_sensors: int = df[group_col].nunique()
        print(f"    ℹ️  Gruppierung nach: '{group_col}' ({num_sensors} Sensoren)")
        
        print("-> [3/4] Verarbeite Layer-basiert (strukturerhaltend)...")
        processed_frames: List[pd.DataFrame] = []
        total_fixes: int = 0
        
        # Layer-basierte Verarbeitung (behält alle Spalten pro Sensor)
        for sensor_id, group in df.groupby(group_col):
            layer: pd.DataFrame = group.copy()
            
            # Ausreißer-Korrektur für Temperatur (3σ-Regel)
            median_val: float = layer['temperature_degrC_abs'].median()
            std_val: float = layer['temperature_degrC_abs'].std()
            
            if std_val > 0:
                outlier_mask: pd.Series = (
                    (layer['temperature_degrC_abs'] - median_val).abs() > (3 * std_val)
                )
                num_fixes: int = outlier_mask.sum()
                
                if num_fixes > 0:
                    layer.loc[outlier_mask, 'temperature_degrC_abs'] = median_val
                    print(f"    ℹ️  {sensor_id}: {num_fixes} Ausreißer korrigiert (>3σ = {3*std_val:.1f}°C)")
                    total_fixes += num_fixes

            # Resampling auf Tages-Median (strukturerhaltend)
            # Aggregation: Temp/Humidity → median, alle anderen Spalten → first
            agg_dict: Dict[str, Any] = {
                'temperature_degrC_abs': 'median',
                'humidity_perc_abs': 'median',
            }
            
            # Alle anderen Spalten (Metadaten) mit .first() erhalten
            for col in layer.columns:
                if col not in [time_col, 'temperature_degrC_abs', 'humidity_perc_abs']:
                    agg_dict[col] = 'first'
            
            daily_layer: pd.DataFrame = (
                layer.set_index(time_col)
                .resample('D')
                .agg(agg_dict)
                .reset_index()
            )
            
            processed_frames.append(daily_layer)

        print("-> [4/4] Speichere transformierte Daten...")
        # Alle Layer zusammenfügen (strukturerhaltend)
        df_final: pd.DataFrame = pd.concat(processed_frames, ignore_index=True)
        
        # Original-Spaltenreihenfolge wiederherstellen
        df_final = df_final[df.columns]

        # Ausgabeverzeichnis sicherstellen
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        
        df_final.to_csv(output_file, index=False)
        
        # Erfolgsstatistik
        _print_success_summary(df_final, output_file, rows_loaded, num_sensors, total_fixes)

    except FileNotFoundError:
        print(f"❌ [FEHLER] Eingabedatei nicht gefunden: {input_file}")
        print("    Führe zuerst load/load_rooms.py aus")
    except KeyError as e:
        print(f"❌ [FEHLER] Erwartete Spalte fehlt: {e}")
        print("    Prüfe das Format von rooms_raw.csv")
    except Exception as e:
        print(f"❌ [FEHLER] Transformation fehlgeschlagen:")
        print(f"   [{type(e).__name__}]: {e}")


def _print_success_summary(
    df_final: pd.DataFrame,
    output_file: str,
    rows_loaded: int,
    num_sensors: int,
    total_fixes: int
) -> None:
    """
    Gibt eine formatierte Erfolgsmeldung mit Statistiken aus.
    
    Args:
        df_final: Transformierter DataFrame mit Tagesmedian-Werten
        output_file: Pfad zur gespeicherten CSV-Datei
        rows_loaded: Anzahl Zeilen in Rohdaten
        num_sensors: Anzahl Sensoren/Devices
        total_fixes: Anzahl korrigierter Ausreißer (gesamt)
    
    Returns:
        None
    """
    print(f"\n✅ [ERFOLG] Rooms-Daten transformiert (strukturerhaltend).")
    print(f"ℹ️  Statistik:")
    print(f"    - Rohdaten: {rows_loaded} Zeilen → {len(df_final)} Sensor-Tage")
    print(f"    - Anzahl Sensoren: {num_sensors}")
    print(f"    - Korrigierte Ausreißer (gesamt): {total_fixes}")
    
    # Zeitraum
    time_col: str = '_time' if '_time' in df_final.columns else 'time'
    if time_col in df_final.columns:
        print(f"    - Zeitraum: {df_final[time_col].min().date()} bis {df_final[time_col].max().date()}")
    
    # Temperaturstatistiken
    if 'temperature_degrC_abs' in df_final.columns:
        temp_min: float = df_final['temperature_degrC_abs'].min()
        temp_max: float = df_final['temperature_degrC_abs'].max()
        temp_mean: float = df_final['temperature_degrC_abs'].mean()
        print(f"    - Temperaturbereich: {temp_min:.1f}°C - {temp_max:.1f}°C (Ø {temp_mean:.1f}°C)")
    
    # Feuchtigkeitsstatistiken
    if 'humidity_perc_abs' in df_final.columns:
        hum_min: float = df_final['humidity_perc_abs'].min()
        hum_max: float = df_final['humidity_perc_abs'].max()
        hum_mean: float = df_final['humidity_perc_abs'].mean()
        print(f"    - Luftfeuchtigkeitsbereich: {hum_min:.1f}% - {hum_max:.1f}% (Ø {hum_mean:.1f}%)")
    
    print(f"    - Datei: {output_file}")
    
    # Tabellenvorschau
    print("\n" + "="*60)
    print("VORSCHAU DER TRANSFORMIERTEN DATEN (erste 5 Zeilen)")
    print("="*60)
    pd.set_option('display.width', 120)
    pd.set_option('display.max_columns', 8)
    pd.set_option('display.max_colwidth', 25)
    
    # Nur Kernfelder für Vorschau
    display_cols: List[str] = [time_col, 'device_id_project', 'temperature_degrC_abs', 'humidity_perc_abs']
    available_cols: List[str] = [col for col in display_cols if col in df_final.columns]
    
    print(df_final[available_cols].head(5).to_string(index=False))
    print("="*60 + "\n")


if __name__ == "__main__":
    process_rooms()