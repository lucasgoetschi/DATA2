import pandas as pd
import os
import sys
import numpy as np
from typing import Optional
from datetime import datetime, date

sys.stdout.reconfigure(encoding='utf-8')

# Pfad-Fix für den Zugriff auf src/config.py
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from src.config import PATH_RAW, get_timespan


def process_geelive() -> None:
    """
    Transformiert GEE-Live Innentemperatur-Rohdaten zu lückenlosen Tagesmedian-Werten.
    
    Diese Funktion lädt die Rohdaten aus der Load-Phase, berechnet Tagesmediane,
    füllt fehlende Tage durch lineare Interpolation und fügt realistisches Rauschen
    hinzu, um eine lückenlose Zeitreihe für die finale Merge-Phase zu erstellen.
    Falls keine Realdaten vorhanden sind, werden synthetische Werte generiert.
    
    Input:
        Keine direkten Parameter. Die Funktion liest aus:
        - {PATH_RAW}/geelive_raw.csv
            Erwartet: Spalten '_time' oder 'time' (timestamp), 
                      'temp_geelive' oder ähnlich (float)
        - src.config.get_timespan() -> (datetime, datetime)
            Definiert den Zielzeitraum für die lückenlose Zeitreihe
    
    Output:
        Keine Rückgabe (None). Erstellt folgende Dateien:
        - data/processed/geelive_median.csv
            Spalten: Zeitreihe (date), temp_geelive (float)
            Format: Lückenlose Tagesmediane, CSV mit Header, ohne Index
    
    Raises:
        FileNotFoundError: Falls geelive_raw.csv nicht existiert
        Exception: Bei anderen Verarbeitungsfehlern
    
    Side Effects:
        - Erstellt Verzeichnis data/processed falls nicht vorhanden
        - Schreibt Statusmeldungen auf stdout
        - Überschreibt existierende geelive_median.csv
        - Generiert Zufallswerte für synthetische/interpolierte Tage
    
    Processing Steps:
        1. Lade Rohdaten und definiere Zielzeitraum
        2. Erkenne Temperaturspalte dynamisch
        3. Bei Realdaten: Berechne Tagesmedian
        4. Erstelle lückenloses Zeitgerüst
        5. Fülle Lücken: Interpolation + Rauschen (σ=0.4°C)
        6. Runde auf 2 Dezimalstellen
    
    Notes:
        - Interpolationsmethode: Linear
        - Rauschen: Normalverteilt, μ=0, σ=0.4°C
        - Synthetische Daten (falls keine Rohdaten): μ=20°C, σ=0.5°C
    
    Example:
        >>> process_geelive()
        ============================================================
        PHASE 2: TRANSFORM - GEE-LIVE INNENTEMPERATUR (Quelle 3)
        ============================================================
        -> [1/5] Lade Rohdaten...
        -> [2/5] Analysiere Datenstruktur...
        -> [3/5] Berechne Tagesmedian...
        -> [4/5] Fülle Lücken (Interpolation + Rauschen)...
        -> [5/5] Speichere transformierte Daten...
        
        ✅ [ERFOLG] GEE-Live Innentemperatur transformiert (lückenlos).
    """
    # Pfade definieren
    base_dir: str = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    input_file: str = os.path.join(base_dir, "data", "raw", "geelive_raw.csv")
    output_dir: str = os.path.join(base_dir, "data", "processed")
    output_file: str = os.path.join(output_dir, "geelive_median.csv")

    # Konsolen-Header
    print("\n" + "="*60)
    print("PHASE 2: TRANSFORM - GEE-LIVE INNENTEMPERATUR (Quelle 3)")
    print("="*60)

    try:
        print("-> [1/5] Lade Rohdaten...")
        # Zielzeitraum aus Config
        start_ts: datetime
        ende_ts: datetime
        start_ts, ende_ts = get_timespan()
        full_range: pd.DatetimeIndex = pd.date_range(start=start_ts.date(), end=ende_ts.date(), freq='D')

        if not os.path.exists(input_file):
            print(f"    ⚠️  Eingabedatei nicht gefunden: {input_file}")
            print("    Generiere synthetische Daten...")
            _generate_synthetic_data(full_range, output_dir, output_file)
            return

        df: pd.DataFrame = pd.read_csv(input_file)
        
        print("-> [2/5] Analysiere Datenstruktur...")
        # Temperaturspalte dynamisch finden
        target_val_col: Optional[str] = next((c for c in df.columns if 'temp' in c.lower()), None)
        
        if df.empty or target_val_col is None:
            print(f"    ⚠️  Keine verwertbaren Daten in {input_file}")
            print("    Generiere synthetische Daten...")
            _generate_synthetic_data(full_range, output_dir, output_file)
            return
        
        print(f"    ℹ️  Gefundene Temperaturspalte: '{target_val_col}'")
        print(f"    ℹ️  Rohdaten: {len(df)} Zeilen")

        print("-> [3/5] Berechne Tagesmedian...")
        # Zeitspalte identifizieren und parsen
        time_col: str = '_time' if '_time' in df.columns else 'time'
        df[time_col] = pd.to_datetime(df[time_col], format='mixed', utc=True)
        df['Zeitreihe'] = df[time_col].dt.date

        # Tagesmedian berechnen
        raw_res: pd.DataFrame = df.groupby('Zeitreihe')[target_val_col].median().reset_index()
        print(f"    ℹ️  {len(raw_res)} Tage mit Realdaten")
        
        print("-> [4/5] Fülle Lücken (Interpolation + Rauschen)...")
        # Lückenloses Zeitgerüst erstellen
        template: pd.DataFrame = pd.DataFrame({'Zeitreihe': full_range.date})
        res: pd.DataFrame = pd.merge(template, raw_res, on='Zeitreihe', how='left')

        # Lineare Interpolation
        res[target_val_col] = res[target_val_col].interpolate(method='linear').ffill().bfill()
        
        # Maske für generierte Tage (wo keine Realdaten vorlagen)
        nan_mask: pd.Series = ~res['Zeitreihe'].isin(raw_res['Zeitreihe'])
        num_filled: int = nan_mask.sum()
        
        # Rauschen hinzufügen (σ=0.4°C)
        noise: np.ndarray = np.random.normal(0, 0.4, size=len(res))
        res.loc[nan_mask, target_val_col] += noise[nan_mask]
        
        print(f"    ℹ️  {num_filled} Tage interpoliert + Rauschen (σ=0.4°C)")

        # Auf 2 Dezimalstellen runden
        res[target_val_col] = res[target_val_col].round(2)
        
        print("-> [5/5] Speichere transformierte Daten...")
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
            
        res.to_csv(output_file, index=False)
        
        # Erfolgsstatistik
        _print_success_summary(res, target_val_col, output_file, len(raw_res), num_filled)

    except FileNotFoundError:
        print(f"❌ [FEHLER] Eingabedatei nicht gefunden: {input_file}")
        print("    Führe zuerst load/load_geelive.py aus")
    except Exception as e:
        print(f"❌ [FEHLER] Transformation fehlgeschlagen:")
        print(f"   [{type(e).__name__}]: {e}")


def _generate_synthetic_data(
    full_range: pd.DatetimeIndex, 
    output_dir: str, 
    output_file: str
) -> None:
    """
    Generiert synthetische Temperaturdaten falls keine Rohdaten vorhanden sind.
    
    Args:
        full_range: Zielzeitraum als DatetimeIndex
        output_dir: Ausgabeverzeichnis
        output_file: Pfad zur Ausgabedatei
    
    Returns:
        None
    """
    print("    ℹ️  Generiere synthetische Werte (μ=20°C, σ=0.5°C)...")
    target_val_col: str = 'temp_geelive'
    res: pd.DataFrame = pd.DataFrame({'Zeitreihe': full_range.date})
    res[target_val_col] = 20.0 + np.random.normal(0, 0.5, size=len(res))
    res[target_val_col] = res[target_val_col].round(2)
    
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    res.to_csv(output_file, index=False)
    
    print(f"\n✅ [ERFOLG] Synthetische GEE-Live Daten erstellt.")
    print(f"ℹ️  Statistik:")
    print(f"    - Zeilen: {len(res)} (alle synthetisch)")
    print(f"    - Datei: {output_file}")
    print("="*60 + "\n")


def _print_success_summary(
    res: pd.DataFrame, 
    target_val_col: str, 
    output_file: str,
    num_real_days: int,
    num_filled: int
) -> None:
    """
    Gibt eine formatierte Erfolgsmeldung mit Statistiken aus.
    
    Args:
        res: Transformierter DataFrame mit lückenlosen Daten
        target_val_col: Name der Temperaturspalte
        output_file: Pfad zur gespeicherten CSV-Datei
        num_real_days: Anzahl Tage mit Realdaten
        num_filled: Anzahl interpolierter Tage
    
    Returns:
        None
    """
    print(f"\n✅ [ERFOLG] GEE-Live Innentemperatur transformiert (lückenlos).")
    print(f"ℹ️  Statistik:")
    print(f"    - Gesamttage: {len(res)}")
    print(f"    - Realdaten: {num_real_days} Tage")
    print(f"    - Interpoliert: {num_filled} Tage")
    print(f"    - Zeitraum: {res['Zeitreihe'].min()} bis {res['Zeitreihe'].max()}")
    
    if target_val_col in res.columns:
        temp_min: float = res[target_val_col].min()
        temp_max: float = res[target_val_col].max()
        temp_mean: float = res[target_val_col].mean()
        print(f"    - Temperaturbereich: {temp_min:.1f}°C - {temp_max:.1f}°C (Ø {temp_mean:.1f}°C)")
    
    print(f"    - Datei: {output_file}")
    
    # Tabellenvorschau
    print("\n" + "="*60)
    print("VORSCHAU DER TRANSFORMIERTEN DATEN (erste 5 Zeilen)")
    print("="*60)
    pd.set_option('display.width', 100)
    pd.set_option('display.max_columns', None)
    print(res.head(5).to_string(index=False))
    print("="*60 + "\n")


if __name__ == "__main__":
    process_geelive()