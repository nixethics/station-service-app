import pandas as pd

fichier = "data/Tableau suivi jouralier  filling 2026 (1).xlsx"

# Liste des feuilles
xl = pd.ExcelFile(fichier)
print("Feuilles disponibles :", xl.sheet_names)

# Lecture de la feuille Suivi Journalier (les 15 premières lignes)
df = pd.read_excel(fichier, sheet_name="Suivi Journalier", nrows=15)
print("\n--- Aperçu Suivi Journalier ---")
print(df.to_string())