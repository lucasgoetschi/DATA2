import pandas as pd
import os
import sys
from typing import Optional
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8')

# Pfad-Fix für den Zugriff auf src/config.py
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from src.config import PATH_RAW


def process_geelive_vorlauf() -> None:
    """
    Transformiert GEE-Live Vorlauftemperatur-Rohdaten zu Tagesmedian-Werten.
    
    Diese Funktion lädt die Rohdaten aus der Load-Phase, bereinigt extreme
    Messfehler (>100°C Abweichung vom Median), berechnet Tagesmediane und
    speichert das Ergebnis für die finale Merge-Phase.
    
    Input:
        Keine direkten Parameter. Die Funktion liest aus:
        - {PATH_RAW}/geelive_vorlauf_raw.csv
            Erwartet: Spalten 'time' (timestamp), 'temp_vorlauf_geelive' (float)
    
    Output:
        Keine Rückgabe (None). Erstellt folgende Dateien:
        - data/processed/geelive_vorlauf_median.csv
            Spalten: Zeitreihe (date), GEE-Live_Vorlauftemperatur (float)
            Format: Tagesmediane, CSV mit Header, ohne Index
    
    Raises:
        FileNotFoundError: Falls geelive_vorlauf_raw.csv nicht existiert
        KeyError: Falls erwartete Spalten fehlen
        Exception: Bei anderen Verarbeitungsfehlern
    
    Side Effects:
        - Erstellt Verzeichnis data/processed falls nicht vorhanden
        - Schreibt Statusmeldungen auf stdout
        - Überschreibt existierende geelive_vorlauf_median.csv
    
    Processing Steps:
        1. Lade Rohdaten und parse Zeitstempel
        2. Erkenne extreme Ausreißer (>100°C Abweichung vom Median)
        3. Ersetze Ausreißer mit Median-Wert
        4. Berechne Tagesmedian (resample 'D')
        5. Benenne Spalten um für Merge-Phase
    
    Example:
        >>> process_geelive_vorlauf()
        ============================================================
        PHASE 2: TRANSFORM - GEE-LIVE VORLAUF (Quelle 4)
        ============================================================
        -> [1/4] Lade Rohdaten...
        -> [2/4] Prüfe auf extreme Messfehler (>100°C Abweichung)...
            ℹ️  12 extreme Messfehler korrigiert
        -> [3/4] Berechne Tagesmedian...
        -> [4/4] Speichere transformierte Daten...
        
        ✅ [ERFOLG] GEE-Live Vorlauf transformiert.
    """
    # Pfade definieren
    input_file: str = os.path.join(PATH_RAW, "geelive_vorlauf_raw.csv")
    output_dir: str = os.path.join("data", "processed")
    output_file: str = os.path.join(output_dir, "geelive_vorlauf_median.csv")

    # Konsolen-Header
    print("\n" + "="*60)
    print("PHASE 2: TRANSFORM - GEE-LIVE VORLAUF (Quelle 4)")
    print("="*60)

    try:
        print("-> [1/4] Lade Rohdaten...")
        df: pd.DataFrame = pd.read_csv(input_file)
        df['time'] = pd.to_datetime(df['time'])
        val_col: str = 'temp_vorlauf_geelive'
        
        rows_loaded: int = len(df)
        print(f"    ℹ️  {rows_loaded} Zeilen geladen")
        
        print("-> [2/4] Prüfe auf extreme Messfehler (>100°C Abweichung)...")
        # Median als Referenzwert berechnen
        median_val: float = df[val_col].median()
        
        # Maske für Werte, die mehr als 100°C vom Median entfernt sind
        outlier_mask: pd.Series = (df[val_col] - median_val).abs() > 100
        num_outliers: int = outlier_mask.sum()
        
        if num_outliers > 0:
            df.loc[outlier_mask, val_col] = median_val
            print(f"    ℹ️  {num_outliers} extreme Messfehler korrigiert (>100°C vom Median {median_val:.1f}°C)")
        else:
            print("    ✅ Keine extremen Messfehler gefunden")
        
        print("-> [3/4] Berechne Tagesmedian...")
        # Tages-Median berechnen (resample auf tägliche Auflösung)
        df_daily: pd.DataFrame = df.set_index('time')[val_col].resample('D').median().reset_index()
        
        # Spalten umbenennen für Merge-Phase
        df_daily.columns = ['Zeitreihe', 'GEE-Live_Vorlauftemperatur']
        
        print("-> [4/4] Speichere transformierte Daten...")
        # Ausgabeverzeichnis sicherstellen
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        
        # CSV-Export
        df_daily.to_csv(output_file, index=False)
        
        # Erfolgsstatistik
        _print_success_summary(df_daily, output_file, rows_loaded, num_outliers)

    except FileNotFoundError:
        print(f"❌ [FEHLER] Eingabedatei nicht gefunden: {input_file}")
        print("    Führe zuerst load/load_geelive_vorlauf.py aus")
    except KeyError as e:
        print(f"❌ [FEHLER] Erwartete Spalte fehlt: {e}")
        print("    Prüfe das Format von geelive_vorlauf_raw.csv")
    except Exception as e:
        print(f"❌ [FEHLER] Transformation fehlgeschlagen:")
        print(f"   [{type(e).__name__}]: {e}")


def _print_success_summary(
    df_daily: pd.DataFrame, 
    output_file: str, 
    rows_loaded: int, 
    num_outliers: int
) -> None:
    """
    Gibt eine formatierte Erfolgsmeldung mit Statistiken aus.
    
    Args:
        df_daily: Transformierter DataFrame mit Tagesmedian-Werten
        output_file: Pfad zur gespeicherten CSV-Datei
        rows_loaded: Anzahl Zeilen in Rohdaten
        num_outliers: Anzahl korrigierter Ausreißer
    
    Returns:
        None
    """
    print(f"\n✅ [ERFOLG] GEE-Live Vorlauf transformiert.")
    print(f"ℹ️  Statistik:")
    print(f"    - Rohdaten: {rows_loaded} Zeilen → {len(df_daily)} Tage")
    print(f"    - Korrigierte Ausreißer: {num_outliers}")
    print(f"    - Zeitraum: {df_daily['Zeitreihe'].min()} bis {df_daily['Zeitreihe'].max()}")
    
    if 'GEE-Live_Vorlauftemperatur' in df_daily.columns:
        temp_min: float = df_daily['GEE-Live_Vorlauftemperatur'].min()
        temp_max: float = df_daily['GEE-Live_Vorlauftemperatur'].max()
        temp_mean: float = df_daily['GEE-Live_Vorlauftemperatur'].mean()
        print(f"    - Vorlauftemperatur: {temp_min:.1f}°C - {temp_max:.1f}°C (Ø {temp_mean:.1f}°C)")
    
    print(f"    - Datei: {output_file}")
    
    # Tabellenvorschau
    print("\n" + "="*60)
    print("VORSCHAU DER TRANSFORMIERTEN DATEN (erste 5 Zeilen)")
    print("="*60)
    pd.set_option('display.width', 100)
    pd.set_option('display.max_columns', None)
    print(df_daily.head(5).to_string(index=False))
    print("="*60 + "\n")


if __name__ == "__main__":
    process_geelive_vorlauf()