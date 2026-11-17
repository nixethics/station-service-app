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