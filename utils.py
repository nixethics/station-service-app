import streamlit as st
from st_supabase_connection import SupabaseConnection
from datetime import date, timedelta


@st.cache_resource
def get_conn():
    return st.connection("supabase", type=SupabaseConnection)


conn = get_conn()


def get_stock_fin_veille(carburant_id: int, jour: date):
    """
    Récupère le dernier stock_fin connu AVANT la date donnée
    (pas forcément la veille exacte : le dernier jour saisi avant T0).
    Retourne (stock_fin, date_source) ou (0.0, None).
    """
    result = (conn.table("mouvements_journaliers")
              .select("date, stock_fin")
              .eq("carburant_id", carburant_id)
              .lt("date", jour.isoformat())
              .order("date", desc=True)
              .limit(1)
              .execute())
    if result.data:
        return float(result.data[0]["stock_fin"]), result.data[0]["date"]
    return 0.0, None

def get_prix_actuel(carburant_id: int):
    """Récupère le prix de vente actuel d'un carburant (prix du jour)."""
    return get_prix_au(carburant_id, date.today())


def get_prix_au(carburant_id: int, jour):
    """
    Récupère le prix de vente en vigueur à une date donnée.
    Utilise la table prix_historique.
    """
    if isinstance(jour, str):
        jour_iso = jour
    else:
        jour_iso = jour.isoformat()

    result = (conn.table("prix_historique")
              .select("prix_vente")
              .eq("carburant_id", carburant_id)
              .lte("date_debut", jour_iso)
              .or_(f"date_fin.is.null,date_fin.gte.{jour_iso}")
              .order("date_debut", desc=True)
              .limit(1)
              .execute())

    if result.data:
        return float(result.data[0]["prix_vente"])

    # Fallback : si rien dans l'historique, on prend le prix du carburant
    fallback = (conn.table("carburants")
                .select("prix_vente_actuel")
                .eq("id", carburant_id)
                .execute())
    if fallback.data:
        return float(fallback.data[0]["prix_vente_actuel"])
    return 0.0

def get_carburants():
    result = conn.table("carburants").select("*").order("id").execute()
    return result.data


def sauvegarder_mouvement(data: dict):
    """Enregistre un mouvement, avec upsert pour éviter les doublons"""
    conn.table("mouvements_journaliers").upsert(
        data, on_conflict="date,carburant_id"
    ).execute()


def log_audit(utilisateur, table_cible, ligne_id, action, ancienne, nouvelle):
    """Enregistre une modification dans audit_log"""
    try:
        conn.table("audit_log").insert({
            "utilisateur": utilisateur or "inconnu",
            "table_cible": table_cible,
            "ligne_id": ligne_id,
            "action": action,
            "ancienne_valeur": ancienne,
            "nouvelle_valeur": nouvelle,
        }).execute()
    except Exception as e:
        st.warning(f"Impossible d'écrire dans le journal d'audit : {e}")

        def recalculer_cascade(carburant_id: int, date_debut_iso: str, utilisateur: str = "cascade"):
    """
    Recalcule en cascade stock_debut et stock_fin de tous les mouvements
    postérieurs à date_debut_iso pour ce carburant.

    - Ne touche PAS aux entrees/ventes (données métier).
    - Applique la règle max(0, stock_fin) : un stock négatif n'est pas reporté.
    - Retourne le nombre de mouvements effectivement modifiés.
    """
    # 1. Récupérer le stock_fin du jour J (qu'on vient d'enregistrer)
    res_jour = (conn.table("mouvements_journaliers")
                .select("stock_fin")
                .eq("carburant_id", carburant_id)
                .eq("date", date_debut_iso)
                .execute())
    if not res_jour.data:
        return 0

    stock_courant = max(0.0, float(res_jour.data[0]["stock_fin"]))

    # 2. Récupérer tous les mouvements suivants, triés par date
    res = (conn.table("mouvements_journaliers")
           .select("id, date, entrees, ventes, stock_debut, stock_fin")
           .eq("carburant_id", carburant_id)
           .gt("date", date_debut_iso)
           .order("date")
           .execute())
    if not res.data:
        return 0

    updated = 0
    for m in res.data:
        ancien_sd = float(m["stock_debut"])
        ancien_sf = float(m["stock_fin"])

        nouveau_sd = stock_courant
        nouveau_sf = nouveau_sd + float(m["entrees"]) - float(m["ventes"])

        # Mettre à jour seulement si ça a changé (tolérance 0.01 L)
        if abs(ancien_sd - nouveau_sd) > 0.01 or abs(ancien_sf - nouveau_sf) > 0.01:
            conn.table("mouvements_journaliers").update({
                "stock_debut": nouveau_sd,
                "stock_fin": nouveau_sf,
            }).eq("id", m["id"]).execute()

            log_audit(
                utilisateur, "mouvements_journaliers", m["id"], "modification",
                {"stock_debut": ancien_sd, "stock_fin": ancien_sf},
                {"stock_debut": nouveau_sd, "stock_fin": nouveau_sf, "raison": "cascade"},
            )
            updated += 1

        # Préparer le stock pour le jour suivant
        stock_courant = max(0.0, nouveau_sf)

    return updated