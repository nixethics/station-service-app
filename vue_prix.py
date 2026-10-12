import streamlit as st
import pandas as pd
from datetime import date, timedelta
from utils import conn, get_carburants, log_audit


def afficher():
    st.header("💵 Prix carburants")
    st.caption("Gérez ici les prix de vente des carburants. "
               "Chaque changement est historisé et n'affecte que "
               "les saisies futures.")

    carburants = get_carburants()
    noms = [c["nom"] for c in carburants]

    # === Prix actuel pour chaque carburant ===
    st.markdown("### 📊 Prix en vigueur aujourd'hui")
    cols = st.columns(len(carburants))
    for i, c in enumerate(carburants):
        res = (conn.table("prix_historique")
               .select("*")
               .eq("carburant_id", c["id"])
               .lte("date_debut", date.today().isoformat())
               .or_(f"date_fin.is.null,date_fin.gte.{date.today().isoformat()}")
               .order("date_debut", desc=True)
               .limit(1)
               .execute())
        with cols[i]:
            if res.data:
                p = res.data[0]
                st.metric(c["nom"], f"{p['prix_vente']:,.0f} F/L")
                if p.get("date_debut"):
                    st.caption(f"Depuis le {p['date_debut']}")
            else:
                st.metric(c["nom"], f"{c['prix_vente_actuel']:,.0f} F/L")
                st.caption("Prix par défaut")

    st.markdown("---")

    # === Formulaire d'ajout ===
    st.markdown("### ➕ Définir un nouveau prix")

    with st.form("form_prix"):
        col1, col2 = st.columns(2)
        with col1:
            carburant_nom = st.selectbox("Carburant", noms, key="prix_carb")
            date_debut = st.date_input(
                "À partir du", value=date.today(), key="prix_date_debut"
            )
            duree = st.selectbox(
                "Durée",
                ["Jusqu'à nouvel ordre", "1 semaine", "2 semaines",
                 "3 semaines", "1 mois", "Date de fin personnalisée"],
                key="prix_duree"
            )
        with col2:
            prix_vente = st.number_input(
                "Nouveau prix de vente (F/L)",
                min_value=0.0, step=10.0, value=750.0,
                key="prix_vente_new"
            )
            prix_achat = st.number_input(
                "Prix d'achat (F/L) — optionnel",
                min_value=0.0, step=10.0, value=0.0,
                key="prix_achat_new"
            )
            notes = st.text_input("Notes (optionnel)", key="prix_notes")

        # Calcul de la date de fin
        date_fin = None
        if duree == "1 semaine":
            date_fin = date_debut + timedelta(days=6)
        elif duree == "2 semaines":
            date_fin = date_debut + timedelta(days=13)
        elif duree == "3 semaines":
            date_fin = date_debut + timedelta(days=20)
        elif duree == "1 mois":
            date_fin = date_debut + timedelta(days=29)
        elif duree == "Date de fin personnalisée":
            date_fin = st.date_input(
                "Date de fin", value=date_debut + timedelta(days=6),
                key="prix_date_fin_custom"
            )
        # Sinon : "Jusqu'à nouvel ordre" → date_fin reste None

        submit = st.form_submit_button("✅ Valider le nouveau prix",
                                       use_container_width=True)

        if submit:
            if prix_vente <= 0:
                st.error("Le prix de vente doit être supérieur à 0.")
            else:
                try:
                    c = next(x for x in carburants if x["nom"] == carburant_nom)

                    # 1. Fermer la période en cours (si elle est encore ouverte)
                    ouverte = (conn.table("prix_historique")
                               .select("*")
                               .eq("carburant_id", c["id"])
                               .is_("date_fin", "null")
                               .execute())
                    for p in (ouverte.data or []):
                        veille = date_debut - timedelta(days=1)
                        conn.table("prix_historique").update({
                            "date_fin": veille.isoformat()
                        }).eq("id", p["id"]).execute()

                    # 2. Insérer la nouvelle période
                    utilisateur = st.session_state.get("utilisateur", {})
                    nom_user = utilisateur.get("nom", "inconnu") if utilisateur else "inconnu"

                    conn.table("prix_historique").insert({
                        "carburant_id": c["id"],
                        "date_debut": date_debut.isoformat(),
                        "date_fin": date_fin.isoformat() if date_fin else None,
                        "prix_vente": prix_vente,
                        "prix_achat": prix_achat if prix_achat > 0 else None,
                        "saisi_par": nom_user,
                        "notes": notes or None,
                    }).execute()

                    # 3. Mettre à jour le prix actuel du carburant (cache)
                    conn.table("carburants").update({
                        "prix_vente_actuel": prix_vente,
                    }).eq("id", c["id"]).execute()

                    # 4. Log audit
                    log_audit(
                        utilisateur=nom_user,
                        table_cible="prix_historique",
                        ligne_id=c["id"],
                        action="creation",
                        ancienne={"prix": c["prix_vente_actuel"]},
                        nouvelle={
                            "prix": prix_vente,
                            "date_debut": date_debut.isoformat(),
                            "date_fin": date_fin.isoformat() if date_fin else None,
                        },
                    )

                    st.success(f"Prix {carburant_nom} mis à jour à {prix_vente:,.0f} F/L ✅")
                    st.rerun()

                except Exception as e:
                    st.error(f"Erreur : {e}")

    st.markdown("---")

    # === Historique complet ===
    st.markdown("### 📜 Historique des prix")

    hist = (conn.table("prix_historique")
            .select("*")
            .order("date_debut", desc=True)
            .execute())

    if hist.data:
        df = pd.DataFrame(hist.data)
        carburants_map = {c["id"]: c["nom"] for c in carburants}
        df["carburant"] = df["carburant_id"].map(carburants_map)
        df = df[["carburant", "date_debut", "date_fin", "prix_vente",
                 "prix_achat", "saisi_par", "notes"]]
        df = df.rename(columns={
            "carburant": "Carburant",
            "date_debut": "Du",
            "date_fin": "Au",
            "prix_vente": "Prix vente",
            "prix_achat": "Prix achat",
            "saisi_par": "Modifié par",
            "notes": "Notes",
        })
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("Aucun historique de prix pour l'instant.")