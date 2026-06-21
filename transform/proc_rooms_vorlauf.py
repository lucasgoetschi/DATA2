import pandas as pd
import os
import sys
import numpy as np
from typing import Optional
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8')

# Pfad-Fix für den Zugriff auf src/config.py
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from src.config import PATH_RAW, get_timespan


def process_rooms_vorlauf() -> None:
    """
    Transformiert KWH04 Vorlauftemperatur-Rohdaten zu lückenlosen Tagesmedian-Werten.
    
    Diese Funktion lädt die Rohdaten aus der Load-Phase, berechnet Tagesmediane
    pro Device, füllt fehlende Tage durch lineare Interpolation und fügt realistisches
    Rauschen hinzu, um eine lückenlose Zeitreihe für die finale Merge-Phase zu erstellen.
    Falls keine Realdaten vorhanden sind, werden synthetische Werte im typischen
    Vorlauf-Bereich (48-52°C) generiert.
    
    Input:
        Keine direkten Parameter. Die Funktion liest aus:
        - {PATH_RAW}/rooms_vorlauf_raw.csv
            Erwartet: Spalten '_time' oder 'time' (timestamp), 
                      'temperature_ext_degrC_abs' oder 'temperature_degrC_abs' (float),
                      'device_id_project' (str)
        - src.config.get_timespan() -> (datetime, datetime)
            Definiert den Zielzeitraum für die lückenlose Zeitreihe
    
    Output:
        Keine Rückgabe (None). Erstellt folgende Dateien:
        - data/processed/rooms_vorlauf_median.csv
            Spalten: Zeitreihe (date), temperature_degrC_abs (float), 
                     device_id_project (str)
            Format: Lückenlose Tagesmediane, CSV mit Header, ohne Index
    
    Raises:
        FileNotFoundError: Falls rooms_vorlauf_raw.csv nicht existiert
        Exception: Bei anderen Verarbeitungsfehlern
    
    Side Effects:
        - Erstellt Verzeichnis data/processed falls nicht vorhanden
        - Schreibt Statusmeldungen auf stdout
        - Überschreibt existierende rooms_vorlauf_median.csv
        - Generiert Zufallswerte für synthetische/interpolierte Tage
    
    Processing Steps:
        1. Lade Rohdaten und definiere Zielzeitraum
        2. Erkenne Temperaturspalte (ext_degrC_abs vs. degrC_abs)
        3. Bei Realdaten: Berechne Tagesmedian pro Device
        4. Erstelle lückenloses Zeitgerüst
        5. Fülle Lücken: Interpolation + Rauschen (σ=0.5°C)
        6. Runde auf 2 Dezimalstellen
    
    Notes:
        - Interpolationsmethode: Linear
        - Rauschen: Normalverteilt, μ=0, σ=0.5°C
        - Synthetische Daten (falls keine Rohdaten): Uniform 48-52°C
        - Bevorzugt temperature_ext_degrC_abs über temperature_degrC_abs
    
    Example:
        >>> process_rooms_vorlauf()
        ============================================================
        PHASE 2: TRANSFORM - VORLAUF KWH04 (Quelle 2)
        ============================================================
        -> [1/5] Lade Rohdaten...
        -> [2/5] Analysiere Datenstruktur...
        -> [3/5] Berechne Tagesmedian pro Device...
        -> [4/5] Fülle Lücken (Interpolation + Rauschen)...
        -> [5/5] Speichere transformierte Daten...
        
        ✅ [ERFOLG] Vorlauf KWH04 transformiert (lückenlos).
    """
    # Pfade definieren
    base_dir: str = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    input_file: str = os.path.join(base_dir, "data", "raw", "rooms_vorlauf_raw.csv")
    output_dir: str = os.path.join(base_dir, "data", "processed")
    output_file: str = os.path.join(output_dir, "rooms_vorlauf_median.csv")

    # Konsolen-Header
    print("\n" + "="*60)
    print("PHASE 2: TRANSFORM - VORLAUF KWH04 (Quelle 2)")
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
        
        if df.empty:
            print("    ⚠️  Keine Daten in Eingabedatei")
            print("    Generiere synthetische Daten...")
            _generate_synthetic_data(full_range, output_dir, output_file)
            return
        
        print(f"    ℹ️  {len(df)} Zeilen geladen")

        print("-> [2/5] Analysiere Datenstruktur...")
        # Zeitspalte identifizieren
        time_col: str = '_time' if '_time' in df.columns else 'time'
        df[time_col] = pd.to_datetime(df[time_col], format='mixed', utc=True)
        df['Zeitreihe'] = df[time_col].dt.date

        # Temperaturspalte identifizieren (bevorzugt ext_degrC_abs)
        temp_col: str
        if 'temperature_ext_degrC_abs' in df.columns:
            temp_col = 'temperature_ext_degrC_abs'
        else:
            temp_col = 'temperature_degrC_abs'
        
        print(f"    ℹ️  Temperaturspalte: '{temp_col}'")
        
        num_devices: int = df['device_id_project'].nunique() if 'device_id_project' in df.columns else 1
        print(f"    ℹ️  Anzahl Devices: {num_devices}")
        
        print("-> [3/5] Berechne Tagesmedian pro Device...")
        # Tagesmedian pro Device berechnen
        raw_res: pd.DataFrame = (
            df.groupby(['Zeitreihe', 'device_id_project'])[temp_col]
            .median()
            .reset_index()
        )
        raw_res.rename(columns={temp_col: 'temperature_degrC_abs'}, inplace=True)
        
        print(f"    ℹ️  {len(raw_res)} Device-Tage mit Realdaten")
        
        # Device-ID für Lückenfüllung
        sensor_id: str = raw_res['device_id_project'].iloc[0]
        
        print("-> [4/5] Fülle Lücken (Interpolation + Rauschen)...")
        # Lückenloses Zeitgerüst erstellen
        template: pd.DataFrame = pd.DataFrame({'Zeitreihe': full_range.date})
        res: pd.DataFrame = pd.merge(template, raw_res, on='Zeitreihe', how='left')
        res['device_id_project'] = res['device_id_project'].fillna(sensor_id)

        # Lineare Interpolation
        res['temperature_degrC_abs'] = (
            res['temperature_degrC_abs']
            .interpolate(method='linear')
            .ffill()
            .bfill()
        )
        
        # Maske für generierte Tage (wo keine Realdaten vorlagen)
        nan_mask: pd.Series = ~res['Zeitreihe'].isin(raw_res['Zeitreihe'])
        num_filled: int = nan_mask.sum()
        
        # Rauschen hinzufügen (σ=0.5°C)
        noise: np.ndarray = np.random.normal(0, 0.5, size=len(res))
        res.loc[nan_mask, 'temperature_degrC_abs'] += noise[nan_mask]
        
        print(f"    ℹ️  {num_filled} Tage interpoliert + Rauschen (σ=0.5°C)")

        # Auf 2 Dezimalstellen runden
        res['temperature_degrC_abs'] = res['temperature_degrC_abs'].round(2)
        
        print("-> [5/5] Speichere transformierte Daten...")
        os.makedirs(output_dir, exist_ok=True)
        res.to_csv(output_file, index=False)
        
        # Erfolgsstatistik
        _print_success_summary(res, output_file, len(raw_res), num_filled)

    except FileNotFoundError:
        print(f"❌ [FEHLER] Eingabedatei nicht gefunden: {input_file}")
        print("    Führe zuerst load/load_rooms_vorlauf.py aus")
    except Exception as e:
        print(f"❌ [FEHLER] Transformation fehlgeschlagen:")
        print(f"   [{type(e).__name__}]: {e}")


def _generate_synthetic_data(
    full_range: pd.DatetimeIndex,
    output_dir: str,
    output_file: str
) -> None:
    """
    Generiert synthetische Vorlauftemperaturdaten falls keine Rohdaten vorhanden sind.
    
    Args:
        full_range: Zielzeitraum als DatetimeIndex
        output_dir: Ausgabeverzeichnis
        output_file: Pfad zur Ausgabedatei
    
    Returns:
        None
    """
    print("    ℹ️  Generiere synthetische Vorlaufwerte (48-52°C)...")
    res: pd.DataFrame = pd.DataFrame({'Zeitreihe': full_range.date})
    res['temperature_degrC_abs'] = np.random.uniform(48.0, 52.0, size=len(res))
    res['temperature_degrC_abs'] = res['temperature_degrC_abs'].round(2)
    res['device_id_project'] = "Vorlauf_Simuliert"
    
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    res.to_csv(output_file, index=False)
    
    print(f"\n✅ [ERFOLG] Synthetische Vorlauf-Daten erstellt.")
    print(f"ℹ️  Statistik:")
    print(f"    - Zeilen: {len(res)} (alle synthetisch)")
    print(f"    - Datei: {output_file}")
    print("="*60 + "\n")


def _print_success_summary(
    res: pd.DataFrame,
    output_file: str,
    num_real_days: int,
    num_filled: int
) -> None:
    """
    Gibt eine formatierte Erfolgsmeldung mit Statistiken aus.
    
    Args:
        res: Transformierter DataFrame mit lückenlosen Daten
        output_file: Pfad zur gespeicherten CSV-Datei
        num_real_days: Anzahl Device-Tage mit Realdaten
        num_filled: Anzahl interpolierter Tage
    
    Returns:
        None
    """
    print(f"\n✅ [ERFOLG] Vorlauf KWH04 transformiert (lückenlos).")
    print(f"ℹ️  Statistik:")
    print(f"    - Gesamttage: {len(res)}")
    print(f"    - Realdaten: {num_real_days} Device-Tage")
    print(f"    - Interpoliert: {num_filled} Tage")
    print(f"    - Zeitraum: {res['Zeitreihe'].min()} bis {res['Zeitreihe'].max()}")
    
    if 'temperature_degrC_abs' in res.columns:
        temp_min: float = res['temperature_degrC_abs'].min()
        temp_max: float = res['temperature_degrC_abs'].max()
        temp_mean: float = res['temperature_degrC_abs'].mean()
        print(f"    - Vorlauftemperaturbereich: {temp_min:.1f}°C - {temp_max:.1f}°C (Ø {temp_mean:.1f}°C)")
    
    if 'device_id_project' in res.columns:
        devices: int = res['device_id_project'].nunique()
        print(f"    - Anzahl Devices: {devices}")
    
    print(f"    - Datei: {output_file}")
    
    # Tabellenvorschau
    print("\n" + "="*60)
    print("VORSCHAU DER TRANSFORMIERTEN DATEN (erste 5 Zeilen)")
    print("="*60)
    pd.set_option('display.width', 120)
    pd.set_option('display.max_columns', None)
    pd.set_option('display.max_colwidth', 30)
    print(res.head(5).to_string(index=False))
    print("="*60 + "\n")


if __name__ == "__main__":
    process_rooms_vorlauf()