import os
import json

# Der Pfad, den du gefunden hast
python_pfad = r"C:\Users\lucas\AppData\Local\Programs\Python\Python313\python.exe"

def setup_vscode():
    # 1. Erstelle den .vscode Ordner, falls er nicht existiert
    if not os.path.exists(".vscode"):
        os.makedirs(".vscode")
        print("Ordner '.vscode' wurde erstellt.")

    # 2. Die Einstellungen definieren
    settings = {
        "python.defaultInterpreterPath": python_pfad,
        "python.terminal.activateEnvInSelectedTerminal": True,
        "python.analysis.extraPaths": [
            r"C:\Users\lucas\AppData\Local\Programs\Python\Python313\python.exe"
        ]
    }

    # 3. In die settings.json schreiben
    with open(".vscode/settings.json", "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=4)
    
    print("-" * 30)
    print("ERFOLG: VS Code wurde auf dein Python 3.13 eingestellt!")
    print(f"Pfad: {python_pfad}")
    print("-" * 30)
    print("BITTE JETZT: Starte VS Code einmal neu (Fenster schließen und öffnen).")

if __name__ == "__main__":
    setup_vscode()