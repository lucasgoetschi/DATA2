import pandas as pd
import os
import sys
import numpy as np
from typing import Optional, List
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8')

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from src.config import PATH_RAW


def process_meteo() -> None:
    """
    Transformiert MeteoSwiss Rohdaten zu bereinigten Tagesmedian-Werten.
    
    Diese Funktion lädt die Rohdaten aus der Load-Phase, erkennt automatisch
    Sensor-/Stationsgruppen, bereinigt Ausreißer (>4σ vom Median), berechnet
    Tagesmediane pro Sensor und speichert das Ergebnis für die finale Merge-Phase.
    Die Verarbeitung erfolgt layer-basiert, d.h. jeder Sensor wird separat behandelt.
    
    Input:
        Keine direkten Parameter. Die Funktion liest aus:
        - {PATH_RAW}/meteo_raw.csv
            Erwartet: Spalten 'time' (timestamp), 'tre200s0' oder 'value' (float),
                      optional 'sensor' oder 'stn' (str) für Gruppierung
    
    Output:
        Keine Rückgabe (None). Erstellt folgende Dateien:
        - data/processed/meteo_median.csv
            Spalten: time (date), tre200s0/value (float), sensor/stn (str), Metadaten
            Format: Tagesmediane pro Sensor, CSV mit Header, ohne Index
    
    Raises:
        FileNotFoundError: Falls meteo_raw.csv nicht existiert
        KeyError: Falls erwartete Spalten fehlen
        Exception: Bei anderen Verarbeitungsfehlern
    
    Side Effects:
        - Erstellt Verzeichnis data/processed falls nicht vorhanden
        - Schreibt Statusmeldungen auf stdout
        - Überschreibt existierende meteo_median.csv
    
    Processing Steps:
        1. Lade Rohdaten und erkenne Gruppierungsspalte (sensor/stn/default)
        2. Pro Sensor/Station (Layer):
           a. Berechne Median und Standardabweichung
           b. Erkenne Ausreißer (>4σ Abweichung)
           c. Ersetze Ausreißer mit Median
           d. Berechne Tagesmedian (resample 'D')
        3. Füge alle Layer zusammen
        4. Speichere konsolidierte Daten
    
    Notes:
        - Ausreißer-Kriterium: |Wert - Median| > 4 × Standardabweichung
        - Layer-basierte Verarbeitung: Jeder Sensor wird isoliert behandelt
        - Fallback: Falls keine Gruppierungsspalte → 'default' Gruppe
    
    Example:
        >>> process_meteo()
        ============================================================
        PHASE 2: TRANSFORM - METEOSWISS (Quelle 1)
        ============================================================
        -> [1/4] Lade Rohdaten...
        -> [2/4] Analysiere Datenstruktur...
        -> [3/4] Verarbeite Layer-basiert (pro Sensor)...
            ℹ️  LUZ: 3 Ausreißer korrigiert
        -> [4/4] Speichere transformierte Daten...
        
        ✅ [ERFOLG] MeteoSwiss Daten transformiert.
    """
    # Pfade definieren
    input_file: str = os.path.join(PATH_RAW, "meteo_raw.csv")
    output_dir: str = os.path.join("data", "processed")
    output_file: str = os.path.join(output_dir, "meteo_median.csv")

    # Konsolen-Header
    print("\n" + "="*60)
    print("PHASE 2: TRANSFORM - METEOSWISS (Quelle 1)")
    print("="*60)

    try:
        print("-> [1/4] Lade Rohdaten...")
        df: pd.DataFrame = pd.read_csv(input_file)
        df['time'] = pd.to_datetime(df['time'])
        
        rows_loaded: int = len(df)
        print(f"    ℹ️  {rows_loaded} Zeilen geladen")
        
        print("-> [2/4] Analysiere Datenstruktur...")
        # Gruppierungsspalte automatisch erkennen
        group_col: str
        if 'sensor' in df.columns:
            group_col = 'sensor'
        elif 'stn' in df.columns:
            group_col = 'stn'
        else:
            df['temp_group'] = 'default'
            group_col = 'temp_group'
        
        num_groups: int = df[group_col].nunique()
        print(f"    ℹ️  Gruppierung nach: '{group_col}' ({num_groups} Gruppen)")
        
        print("-> [3/4] Verarbeite Layer-basiert (pro Sensor)...")
        processed_frames: List[pd.DataFrame] = []
        total_corrections: int = 0

        for sensor_id, group in df.groupby(group_col):
            layer: pd.DataFrame = group.copy()
            
            # Wertespalte identifizieren
            val_col: str = 'tre200s0' if 'tre200s0' in layer.columns else 'value'
            
            # Ausreißer-Erkennung: >4σ vom Median
            median_val: float = layer[val_col].median()
            std_val: float = layer[val_col].std()
            
            if std_val > 0:
                outlier_mask: pd.Series = (layer[val_col] - median_val).abs() > (4 * std_val)
                num_fixes: int = outlier_mask.sum()
                
                if num_fixes > 0:
                    layer.loc[outlier_mask, val_col] = median_val
                    print(f"    ℹ️  {sensor_id}: {num_fixes} Ausreißer korrigiert (>4σ = {4*std_val:.1f}°C)")
                    total_corrections += num_fixes
            
            # Tagesmedian berechnen
            daily_layer: pd.DataFrame = (
                layer.set_index('time')
                .resample('D')
                .median(numeric_only=True)
                .reset_index()
            )
            daily_layer[group_col] = sensor_id
            
            # Metadaten-Spalten übernehmen (erste Zeile jeder Gruppe)
            for col in df.columns:
                if col not in daily_layer.columns and col in group.columns:
                    daily_layer[col] = group[col].iloc[0]
            
            processed_frames.append(daily_layer)

        print("-> [4/4] Speichere transformierte Daten...")
        # Alle Layer zusammenführen
        df_final: pd.DataFrame = pd.concat(processed_frames, ignore_index=True)
        
        # Temporäre Gruppierungsspalte entfernen
        if 'temp_group' in df_final.columns:
            df_final = df_final.drop(columns=['temp_group'])
        
        # Spaltenreihenfolge beibehalten
        available_cols: List[str] = [c for c in df.columns if c in df_final.columns]
        df_final = df_final[available_cols]

        # Ausgabeverzeichnis sicherstellen
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        
        df_final.to_csv(output_file, index=False)
        
        # Erfolgsstatistik
        _print_success_summary(df_final, output_file, rows_loaded, num_groups, total_corrections)

    except FileNotFoundError:
        print(f"❌ [FEHLER] Eingabedatei nicht gefunden: {input_file}")
        print("    Führe zuerst load/load_meteo.py aus")
    except KeyError as e:
        print(f"❌ [FEHLER] Erwartete Spalte fehlt: {e}")
        print("    Prüfe das Format von meteo_raw.csv")
    except Exception as e:
        print(f"❌ [FEHLER] Transformation fehlgeschlagen:")
        print(f"   [{type(e).__name__}]: {e}")


def _print_success_summary(
    df_final: pd.DataFrame,
    output_file: str,
    rows_loaded: int,
    num_groups: int,
    total_corrections: int
) -> None:
    """
    Gibt eine formatierte Erfolgsmeldung mit Statistiken aus.
    
    Args:
        df_final: Transformierter DataFrame mit Tagesmedian-Werten
        output_file: Pfad zur gespeicherten CSV-Datei
        rows_loaded: Anzahl Zeilen in Rohdaten
        num_groups: Anzahl Sensor/Station-Gruppen
        total_corrections: Anzahl korrigierter Ausreißer (gesamt)
    
    Returns:
        None
    """
    print(f"\n✅ [ERFOLG] MeteoSwiss Daten transformiert.")
    print(f"ℹ️  Statistik:")
    print(f"    - Rohdaten: {rows_loaded} Zeilen → {len(df_final)} Tage")
    print(f"    - Anzahl Layer (Sensoren): {num_groups}")
    print(f"    - Korrigierte Ausreißer (gesamt): {total_corrections}")
    
    if 'time' in df_final.columns:
        print(f"    - Zeitraum: {df_final['time'].min().date()} bis {df_final['time'].max().date()}")
    
    # Temperaturstatistiken
    val_col: Optional[str] = None
    if 'tre200s0' in df_final.columns:
        val_col = 'tre200s0'
    elif 'value' in df_final.columns:
        val_col = 'value'
    
    if val_col:
        temp_min: float = df_final[val_col].min()
        temp_max: float = df_final[val_col].max()
        temp_mean: float = df_final[val_col].mean()
        print(f"    - Außentemperaturbereich: {temp_min:.1f}°C - {temp_max:.1f}°C (Ø {temp_mean:.1f}°C)")
    
    print(f"    - Datei: {output_file}")
    
    # Tabellenvorschau
    print("\n" + "="*60)
    print("VORSCHAU DER TRANSFORMIERTEN DATEN (erste 5 Zeilen)")
    print("="*60)
    pd.set_option('display.width', 120)
    pd.set_option('display.max_columns', None)
    pd.set_option('display.max_colwidth', 25)
    print(df_final.head(5).to_string(index=False))
    print("="*60 + "\n")


if __name__ == "__main__":
    process_meteo()