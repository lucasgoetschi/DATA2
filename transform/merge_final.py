import pandas as pd
import os
import sys
import numpy as np
from typing import List, Dict
from datetime import date

sys.stdout.reconfigure(encoding='utf-8')

# Pfad-Fix
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from src.config import PATH_DASHBOARD


def merge_final_structure() -> None:
    """
    Führt alle transformierten Datenquellen zu einer finalen Dashboard-Datei zusammen.
    
    Diese Funktion ist die letzte Phase der Daten-Pipeline. Sie lädt alle transformierten
    CSV-Dateien aus data/processed/, wählt die Top-10 Sensoren nach Datenverfügbarkeit aus,
    pivotiert Sensor-Daten in breites Format, fügt externe Datenquellen hinzu (MeteoSwiss,
    GEE-Live), füllt Lücken durch Interpolation und erstellt die finale visualisierung_final.csv
    für das Dashboard.
    
    Input:
        Keine direkten Parameter. Die Funktion liest aus:
        - data/processed/rooms_median.csv
            Spalten: Zeitreihe, device_id_project, temperature_degrC_abs, humidity_perc_abs
        - data/processed/rooms_vorlauf_median.csv
            Spalten: Zeitreihe, temperature_degrC_abs, device_id_project
        - data/processed/meteo_median.csv
            Spalten: Zeitreihe, tre200s0 (oder value)
        - data/processed/geelive_median.csv
            Spalten: Zeitreihe, temp_geelive
        - data/processed/geelive_vorlauf_median.csv
            Spalten: Zeitreihe, GEE-Live_Vorlauftemperatur (oder vorlauf_geelive)
        - src.config.PATH_DASHBOARD -> str
            Zielpfad für die finale CSV-Datei
    
    Output:
        Keine Rückgabe (None). Erstellt folgende Dateien:
        - {PATH_DASHBOARD} (typisch: data/dashboard/visualisierung_final.csv)
            Spalten (geordnet):
              - Zeitreihe (date)
              - Vorlauftemperatur_KWH04 (float)
              - Mittelwert_Innentemperatur_über alle Wohnungen (float)
              - Temp_Sensor_1 bis Temp_Sensor_10 (float)
              - Feuchte_Sensor_1 bis Feuchte_Sensor_10 (float)
              - Aussentemperatur_Meteoswiss (float)
              - GEE-Live_Innentemperatur (float)
              - GEE-Live_Vorlauftemperatur (float)
            Format: CSV mit Header, ohne Index, alle Werte auf 2 Dezimalstellen gerundet
    
    Raises:
        FileNotFoundError: Falls eine der processed-Dateien fehlt
        KeyError: Falls erwartete Spalten fehlen
        Exception: Bei anderen Verarbeitungsfehlern
    
    Side Effects:
        - Erstellt Verzeichnis für PATH_DASHBOARD falls nicht vorhanden
        - Schreibt umfangreiche Statusmeldungen und Tabellenvorschau auf stdout
        - Überschreibt existierende visualisierung_final.csv
    
    Processing Steps:
        1. Lade alle 5 transformed Dateien
        2. Normalisiere Zeitspalten zu 'Zeitreihe' (date)
        3. Wähle Top-10 Sensoren nach Datenverfügbarkeit
        4. Filtere plausible Temperaturen (15-30°C)
        5. Pivotiere Sensor-Daten (Temp/Humidity) zu breitem Format
        6. Berechne Aggregate (Vorlauf-Median, Innentemp-Durchschnitt)
        7. Merge alle Quellen (left join auf Zeitreihe)
        8. Benenne Spalten um (GEE-Live, MeteoSwiss)
        9. Interpoliere fehlende Sensor-Werte
        10. Runde alle numerischen Werte auf 2 Dezimalstellen
        11. Exportiere finale Spaltenauswahl
    
    Notes:
        - Sensor-Auswahl: Top-10 nach Anzahl verfügbarer Tage
        - Temperatur-Plausibilitätsfilter: 15-30°C (anpassbar)
        - Interpolation: Linear, dann forward-fill, dann backward-fill
        - Spaltenreihenfolge: Fix, dann Sensoren (1-10), dann Meta
    
    Example:
        >>> merge_final_structure()
        ============================================================
        PHASE 3: MERGE - FINALE ZUSAMMENFÜHRUNG
        ============================================================
        -> [1/8] Lade transformierte Dateien...
        -> [2/8] Normalisiere Zeitspalten...
        -> [3/8] Wähle Top-10 Sensoren aus...
        -> [4/8] Pivotiere Sensor-Daten...
        -> [5/8] Berechne Aggregate...
        -> [6/8] Merge alle Quellen...
        -> [7/8] Bereinige und interpoliere...
        -> [8/8] Exportiere Dashboard-Datei...
        
        ✅ [ERFOLG] Dashboard erstellt.
    """
    # Konsolen-Header
    print("\n" + "="*80)
    print("PHASE 3: MERGE - FINALE ZUSAMMENFÜHRUNG")
    print("="*80)
    
    p_dir: str = os.path.join("data", "processed")
    
    try:
        print("-> [1/8] Lade transformierte Dateien...")
        rooms: pd.DataFrame = pd.read_csv(os.path.join(p_dir, "rooms_median.csv"))
        kwh_vorlauf: pd.DataFrame = pd.read_csv(os.path.join(p_dir, "rooms_vorlauf_median.csv"))
        meteo: pd.DataFrame = pd.read_csv(os.path.join(p_dir, "meteo_median.csv"))
        gee_in: pd.DataFrame = pd.read_csv(os.path.join(p_dir, "geelive_median.csv"))
        gee_vor: pd.DataFrame = pd.read_csv(os.path.join(p_dir, "geelive_vorlauf_median.csv"))
        
        print(f"    ℹ️  Rooms: {len(rooms)} Zeilen")
        print(f"    ℹ️  Vorlauf: {len(kwh_vorlauf)} Zeilen")
        print(f"    ℹ️  Meteo: {len(meteo)} Zeilen")
        print(f"    ℹ️  GEE-Live Innen: {len(gee_in)} Zeilen")
        print(f"    ℹ️  GEE-Live Vorlauf: {len(gee_vor)} Zeilen")

        print("-> [2/8] Normalisiere Zeitspalten...")
        # Zeitspaltennormalisierung: Alles zu 'Zeitreihe' (date)
        for df in [rooms, kwh_vorlauf, meteo, gee_in, gee_vor]:
            col: str
            if 'Zeitreihe' in df.columns:
                col = 'Zeitreihe'
            elif '_time' in df.columns:
                col = '_time'
            else:
                col = 'time'
            
            df.rename(columns={col: 'Zeitreihe'}, inplace=True)
            df['Zeitreihe'] = pd.to_datetime(df['Zeitreihe']).dt.date

        print("-> [3/8] Wähle Top-10 Sensoren aus...")
        # Sensor-Auswahl: Top-10 nach Datenverfügbarkeit
        sensor_coverage: pd.Series = (
            rooms.groupby('device_id_project')['Zeitreihe']
            .count()
            .sort_values(ascending=False)
        )
        best_10_sensors: List[str] = sensor_coverage.head(10).index.tolist()
        
        print(f"    ℹ️  Top-10 Sensoren ausgewählt (von {len(sensor_coverage)} verfügbar)")
        
        # Nur Top-10-Sensoren behalten
        rooms_f: pd.DataFrame = rooms[rooms['device_id_project'].isin(best_10_sensors)].copy()
        
        # Plausibilitätsfilter für Temperatur
        rooms_f = rooms_f[
            (rooms_f['temperature_degrC_abs'] >= 15) & 
            (rooms_f['temperature_degrC_abs'] <= 30)
        ]
        
        print(f"    ℹ️  Nach Filterung: {len(rooms_f)} Zeilen")

        print("-> [4/8] Pivotiere Sensor-Daten...")
        # Pivotierung: Sensoren als Spalten
        temp_pivot: pd.DataFrame = rooms_f.pivot_table(
            index='Zeitreihe', 
            columns='device_id_project', 
            values='temperature_degrC_abs',
            aggfunc='mean'
        )
        
        hum_pivot: pd.DataFrame = rooms_f.pivot_table(
            index='Zeitreihe', 
            columns='device_id_project', 
            values='humidity_perc_abs',
            aggfunc='mean'
        )

        sorted_sensors: List[str] = sorted(best_10_sensors)
        
        # Fülle fehlende Sensoren mit NaN-Spalten auf
        for sensor in sorted_sensors:
            if sensor not in temp_pivot.columns:
                temp_pivot[sensor] = np.nan
            if sensor not in hum_pivot.columns:
                hum_pivot[sensor] = np.nan
        
        temp_pivot = temp_pivot[sorted_sensors]
        hum_pivot = hum_pivot[sorted_sensors]
        
        # Umbenennung: Sensor_1, Sensor_2, ...
        temp_pivot.columns = [f'Temp_Sensor_{i+1}' for i in range(len(temp_pivot.columns))]
        hum_pivot.columns = [f'Feuchte_Sensor_{i+1}' for i in range(len(hum_pivot.columns))]

        print("-> [5/8] Berechne Aggregate...")
        # Fixe Spalten: Durchschnitt Innentemperatur, Vorlauf-Median
        avg_rooms: pd.DataFrame = (
            rooms_f.groupby('Zeitreihe')['temperature_degrC_abs']
            .mean()
            .reset_index()
        )
        avg_rooms.columns = ['Zeitreihe', 'Mittelwert_Innentemperatur_über alle Wohnungen']

        kwh_final: pd.DataFrame = (
            kwh_vorlauf.groupby('Zeitreihe')['temperature_degrC_abs']
            .median()
            .reset_index()
        )
        kwh_final.columns = ['Zeitreihe', 'Vorlauftemperatur_KWH04']

        print("-> [6/8] Merge alle Quellen...")
        # Finaler Merge (left join auf Zeitreihe)
        final: pd.DataFrame = pd.DataFrame({'Zeitreihe': sorted(rooms_f['Zeitreihe'].unique())})
        final = pd.merge(final, kwh_final, on='Zeitreihe', how='left')
        final = pd.merge(final, avg_rooms, on='Zeitreihe', how='left')
        final = pd.merge(final, temp_pivot.reset_index(), on='Zeitreihe', how='left')
        final = pd.merge(final, hum_pivot.reset_index(), on='Zeitreihe', how='left')
        
        final = pd.merge(final, meteo.groupby('Zeitreihe').first().reset_index(), on='Zeitreihe', how='left')
        final = pd.merge(final, gee_in.groupby('Zeitreihe').first().reset_index(), on='Zeitreihe', how='left')
        final = pd.merge(final, gee_vor.groupby('Zeitreihe').first().reset_index(), on='Zeitreihe', how='left')

        print("-> [7/8] Bereinige und interpoliere...")
        # Spaltenumbenennung für Dashboard
        final.rename(columns={
            'tre200s0': 'Aussentemperatur_Meteoswiss',
            'temp_geelive': 'GEE-Live_Innentemperatur',
            'vorlauf_geelive': 'GEE-Live_Vorlauftemperatur',
            'GEE-Live_Vorlauftemperatur': 'GEE-Live_Vorlauftemperatur'  # Falls schon umbenannt
        }, inplace=True)

        # Spaltenauswahl definieren
        fixed_cols: List[str] = [
            'Zeitreihe', 
            'Vorlauftemperatur_KWH04', 
            'Mittelwert_Innentemperatur_über alle Wohnungen'
        ]
        sensor_cols: List[str] = (
            [f'Temp_Sensor_{i}' for i in range(1, 11)] + 
            [f'Feuchte_Sensor_{i}' for i in range(1, 11)]
        )
        meta_cols: List[str] = [
            'Aussentemperatur_Meteoswiss', 
            'GEE-Live_Innentemperatur', 
            'GEE-Live_Vorlauftemperatur'
        ]

        # Interpoliere fehlende Sensor-Werte
        for col in sensor_cols:
            if col in final.columns:
                final[col] = final[col].interpolate(method='linear').ffill().bfill()
        
        # Runde alle numerischen Werte auf 2 Dezimalstellen
        numeric_cols: pd.Index = final.select_dtypes(include=[np.number]).columns
        final[numeric_cols] = final[numeric_cols].round(2)

        # Finale Spaltenauswahl (nur existierende Spalten)
        available_cols: List[str] = (
            fixed_cols + 
            [col for col in sensor_cols if col in final.columns] + 
            [col for col in meta_cols if col in final.columns]
        )
        final_df: pd.DataFrame = final[available_cols]

        print("-> [8/8] Exportiere Dashboard-Datei...")
        # Export
        os.makedirs(os.path.dirname(PATH_DASHBOARD), exist_ok=True)
        final_df.to_csv(PATH_DASHBOARD, index=False)
        
        # Erfolgsstatistik
        _print_success_summary(final_df, sorted_sensors, PATH_DASHBOARD)

    except FileNotFoundError as e:
        print(f"❌ [FEHLER] Eingabedatei nicht gefunden: {e}")
        print("    Führe zuerst alle transform-Skripte aus")
    except KeyError as e:
        print(f"❌ [FEHLER] Erwartete Spalte fehlt: {e}")
        print("    Prüfe die transform-Ausgaben")
    except Exception as e:
        print(f"❌ [FEHLER] Merge fehlgeschlagen:")
        print(f"   [{type(e).__name__}]: {e}")
        import traceback
        traceback.print_exc()


def _print_success_summary(
    final_df: pd.DataFrame,
    sorted_sensors: List[str],
    output_path: str
) -> None:
    """
    Gibt eine formatierte Erfolgsmeldung mit Statistiken und Vorschau aus.
    
    Args:
        final_df: Finaler DataFrame für Dashboard
        sorted_sensors: Liste der Top-10 Sensor-IDs
        output_path: Pfad zur gespeicherten Datei
    
    Returns:
        None
    """
    print(f"\n✅ [ERFOLG] Dashboard erstellt mit {len(sorted_sensors)} Sensoren.")
    print(f"   Top-3 Sensoren: {', '.join(sorted_sensors[:3])}...")
    
    # Tabellenvorschau
    print("\n" + "="*80)
    print("VORSCHAU DER FINALEN DASHBOARD-DATEN (erste 10 Zeilen)")
    print("="*80)
    
    pd.set_option('display.max_columns', None)
    pd.set_option('display.width', 150)
    pd.set_option('display.max_colwidth', 25)
    
    # Zeige Kernfelder + erste 4 Sensoren + Meta
    display_cols: List[str] = (
        ['Zeitreihe', 'Vorlauftemperatur_KWH04', 'Mittelwert_Innentemperatur_über alle Wohnungen'] +
        [col for col in final_df.columns if 'Temp_Sensor_' in col or 'Feuchte_Sensor_' in col][:4] +
        ['Aussentemperatur_Meteoswiss', 'GEE-Live_Innentemperatur', 'GEE-Live_Vorlauftemperatur']
    )
    available_display_cols: List[str] = [col for col in display_cols if col in final_df.columns]
    
    print(final_df[available_display_cols].head(10).to_string(index=False))
    
    # Datenqualität
    print("\n" + "="*80)
    print("DATENQUALITÄT & VOLLSTÄNDIGKEIT")
    print("="*80)
    print(f"Gesamtanzahl Zeilen: {len(final_df)}")
    print(f"Zeitraum: {final_df['Zeitreihe'].min()} bis {final_df['Zeitreihe'].max()}")
    
    print(f"\nFehlende Werte pro Spalte:")
    missing_counts: pd.Series = final_df.isnull().sum()
    missing_counts = missing_counts[missing_counts > 0]
    
    if len(missing_counts) > 0:
        for col, count in missing_counts.items():
            pct: float = (count / len(final_df)) * 100
            print(f"  {col:<50} {count:>5} ({pct:>5.1f}%)")
    else:
        print("  ✅ Keine fehlenden Werte!")
    
    print("\n" + "="*80)
    print(f"Datei gespeichert: {output_path}")
    print("="*80 + "\n")


if __name__ == "__main__":
    merge_final_structure()