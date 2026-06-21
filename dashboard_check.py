import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt
import os
import numpy as np
from typing import List, Optional

# --- SEITENKONFIGURATION ---
st.set_page_config(
    page_title="Datenqualitäts-Check",
    page_icon="🔍",
    layout="wide"
)

def load_data(file_path: str) -> Optional[pd.DataFrame]:
    """Lädt die CSV-Datei und transformiert die Zeitspalte."""
    if not os.path.exists(file_path):
        return None
    
    df = pd.read_csv(file_path)
    if 'Zeitreihe' in df.columns:
        df['Zeitreihe'] = pd.to_datetime(df['Zeitreihe'])
    return df

def main() -> None:
    st.title("🔍 Quality Check: visualisierung_final.csv")
    st.markdown("Überprüfe hier die generierten und echten Werte auf Plausibilität.")

    # --- PFAD-DEFINITION ---
    # Wir suchen im Unterordner data/dashboard relativ zum Skript-Standort
    base_dir: str = os.path.dirname(os.path.abspath(__file__))
    file_path: str = os.path.join(base_dir, "data", "dashboard", "visualisierung_final.csv")

    df: Optional[pd.DataFrame] = load_data(file_path)

    if df is None:
        st.error(f"❌ Datei nicht gefunden!")
        st.info(f"Gesuchter Pfad: `{file_path}`")
        st.warning("Bitte stelle sicher, dass die Pipeline (`run_pipeline.py`) erfolgreich durchgelaufen ist.")
        return

    # --- SIDEBAR FILTER ---
    st.sidebar.header("Anzeige-Optionen")
    show_individual: bool = st.sidebar.checkbox("Einzelne Wohnraumsensoren (Top 10)", value=True)
    
    # Metriken anzeigen
    col_m1, col_m2, col_m3 = st.columns(3)
    with col_m1:
        st.metric("Anzahl Tage", len(df))
    with col_m2:
        st.metric("Ø Vorlauf KWH04", f"{df['Vorlauftemperatur_KWH04'].mean():.2f} °C")
    with col_m3:
        st.metric("Ø Innentemp. (Schnitt)", f"{df['Mittelwert_Innentemperatur_über alle Wohnungen'].mean():.2f} °C")

    # --- PLOT 1: TEMPERATUREN ---
    st.subheader("🌡️ Temperaturverläufe (Lückenlos)")
    
    fig, ax = plt.subplots(figsize=(12, 5))
    
    # 1. Vorlauf KWH04 (Quelle 2)
    ax.plot(df['Zeitreihe'], df['Vorlauftemperatur_KWH04'], 
            label="Vorlauf KWH04 (interpoliert/noise)", color="#d63031", linewidth=2, linestyle="--")
    
    # 2. Mittelwert Wohnungen
    ax.plot(df['Zeitreihe'], df['Mittelwert_Innentemperatur_über alle Wohnungen'], 
            label="Schnitt aller Wohnungen", color="#2d3436", linewidth=3)
    
    # 3. Außen (Meteo)
    if 'Aussentemperatur_Meteoswiss' in df.columns:
        ax.plot(df['Zeitreihe'], df['Aussentemperatur_Meteoswiss'], 
                label="Außentemperatur (Meteo)", color="#0984e3", alpha=0.4)

    # 4. Einzelne Sensoren (Die Top 10 Spalten)
    if show_individual:
        temp_cols: List[str] = [c for c in df.columns if "Temp_Sensor" in c]
        for i, col in enumerate(temp_cols):
            ax.plot(df['Zeitreihe'], df[col], alpha=0.15, linewidth=1, color="gray")

    ax.set_ylabel("Temperatur [°C]")
    ax.legend(loc='upper left', bbox_to_anchor=(1, 1))
    ax.grid(True, linestyle=':', alpha=0.6)
    plt.xticks(rotation=45)
    st.pyplot(fig)

    # --- PLOT 2: FEUCHTIGKEIT ---
    st.subheader("💧 Luftfeuchtigkeit der Top 10 Wohnungen")
    
    fig_hum, ax_hum = plt.subplots(figsize=(12, 3))
    hum_cols: List[str] = [c for c in df.columns if "Feuchte_Sensor" in c]
    
    for col in hum_cols:
        ax_hum.plot(df['Zeitreihe'], df[col], alpha=0.4)
    
    ax_hum.set_ylabel("rel. Feuchte [%]")
    ax_hum.set_ylim(0, 100)
    ax_hum.grid(True, linestyle=':', alpha=0.6)
    st.pyplot(fig_hum)

    # --- PLOT 3: GEE-LIVE VERGLEICH ---
    st.subheader("🔗 GEE-Live System-Check")
    
    fig_gee, ax_gee = plt.subplots(figsize=(12, 3))
    if 'GEE-Live_Vorlauftemperatur' in df.columns:
        ax_gee.plot(df['Zeitreihe'], df['Vorlauftemperatur_KWH04'], label="KWH04 (Quelle 2)", color="#d63031")
        ax_gee.plot(df['Zeitreihe'], df['GEE-Live_Vorlauftemperatur'], label="GEE-Live (Quelle 4)", color="#fdcb6e")
        ax_gee.legend()
        ax_gee.set_ylabel("Vorlauf [°C]")
        ax_gee.grid(True, linestyle=':', alpha=0.6)
        st.pyplot(fig_gee)

    # --- ROHDATEN ---
    with st.expander("Tabelle der Rohdaten anzeigen"):
        st.dataframe(df)

if __name__ == "__main__":
    main()