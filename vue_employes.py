import streamlit as st
import pandas as pd
from datetime import date, timedelta
from utils import conn, log_audit

def get_initiales():
    u = st.session_state.get("utilisateur", {})
    nom = u.get("nom", "Inconnu") if u else "Inconnu"
    return "".join([p[0] for p in nom.split()]).upper()[:3]

def get_employes():
    res = conn.table("employes").select("*").eq("actif", True).order("nom").execute()
    return res.data or []

# ============================================================
# Onglet 1 — Émargement
# ============================================================
def onglet_emargement():
    st.subheader("📋 Émargement du jour")
    jour = st.date_input("Date", value=date.today(), key="em_jour")
    employes = get_employes()
    
    res_existant = conn.table("emargements").select("*").eq("date", jour.isoformat()).execute()
    existants = {e["employe_id"]: e["type_journee"] for e in (res_existant.data or [])}

    saisies = []
    for emp in employes:
        col1, col2 = st.columns([2, 3])
        with col1:
            st.write(f"**{emp['nom']}**")
        with col2:
            options = ["Présent (journée)", "Présent (demi-journée)", "Absent"]
            mapping = {"Présent (journée)": "journee", "Présent (demi-journée)": "demi", "Absent": None}
            index_defaut = 0
            if emp["id"] in existants:
                if existants[emp["id"]] == "demi": index_defaut = 1
                elif existants[emp["id"]] is None: index_defaut = 2
            
            choix = st.radio(f"Statut {emp['nom']}", options, index=index_defaut, horizontal=True, key=f"em_{emp['id']}", label_visibility="collapsed")
            saisies.append({"employe_id": emp["id"], "type_journee": mapping[choix]})

    if st.button("💾 Enregistrer l'émargement", type="primary", use_container_width=True):
        conn.table("emargements").delete().eq("date", jour.isoformat()).execute()
        for s in saisies:
            if s["type_journee"] is not None:
                conn.table("emargements").insert({
                    "employe_id": s["employe_id"], "date": jour.isoformat(),
                    "type_journee": s["type_journee"], "saisi_par": get_initiales()
                }).execute()
        st.success("Émargement enregistré ✅")
        st.balloons()

# ============================================================
# Onglet 2 — Mouvements (Avances, Primes, Pénalités)
# ============================================================
def onglet_mouvements():
    st.subheader("💰 Avances, Primes & Pénalités")
    employes = get_employes()
    noms = [e["nom"] for e in employes]

    with st.form("form_mouvement"):
        c1, c2, c3, c4 = st.columns([2, 1.5, 1.5, 1.5])
        emp_nom = c1.selectbox("Employé", noms, key="mvt_emp")
        date_mvt = c2.date_input("Date", value=date.today(), key="mvt_date")
        type_mvt = c3.selectbox("Type", ["Avance sur salaire", "Prime / Bonus", "Pénalité"], key="mvt_type")
        montant = c4.number_input("Montant (F)", min_value=0.0, step=1000.0, key="mvt_montant")
        
        motif = st.text_input("Motif / Raison", key="mvt_motif")
        
        if st.form_submit_button("💾 Enregistrer", use_container_width=True) and montant > 0 and motif:
            emp = next(e for e in employes if e["nom"] == emp_nom)
            type_db = "avance" if "Avance" in type_mvt else ("prime" if "Prime" in type_mvt else "penalite")
            conn.table("mouvements_employes").insert({
                "employe_id": emp["id"], "date": date_mvt.isoformat(),
                "type": type_db, "montant": montant, "motif": motif, "saisi_par": get_initiales()
            }).execute()
            st.success("Mouvement enregistré ✅")
            st.rerun()

    st.markdown("---")
    st.markdown("### 📋 Historique du mois en cours")
    debut_mois = date.today().replace(day=1)
    res = conn.table("mouvements_employes").select("*").gte("date", debut_mois.isoformat()).order("date", desc=True).execute()
    
    if res.data:
        df = pd.DataFrame(res.data)
        df["Employé"] = df["employe_id"].map({e["id"]: e["nom"] for e in employes})
        df["Type"] = df["type"].map({"avance": "Avance", "prime": "Prime", "penalite": "Pénalité"})
        st.dataframe(df[["date", "Employé", "Type", "montant", "motif"]].rename(columns={"date": "Date", "montant": "Montant (F)"}), use_container_width=True, hide_index=True)

# ============================================================
# Onglet 3 — Récapitulatif / Charge Salariale
# ============================================================
def onglet_recap_mois():
    st.subheader("💵 Charge Salariale du mois")
    
    mois = st.date_input("Mois", value=date.today(), key="recap_mois")
    debut = mois.replace(day=1)
    fin = (debut + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    
    employes = get_employes()
    if not employes: return

    # Calcul des jours ouvrés
    jours_ouvres = sum(1 for d in (debut + timedelta(days=i) for i in range((fin - debut).days + 1)) if d.weekday() < 5)
    
    res_em = conn.table("emargements").select("*").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
    res_mvt = conn.table("mouvements_employes").select("*").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
    mvt_data = res_mvt.data or []

    lignes = []
    total_a_payer = 0

    for emp in employes:
        # Jours travaillés
        em_emp = [e for e in (res_em.data or []) if e["employe_id"] == emp["id"]]
        jc = sum(1 for e in em_emp if e["type_journee"] == "journee")
        dj = sum(1 for e in em_emp if e["type_journee"] == "demi")
        total_jours = jc + (dj * 0.5)
        
        # Salaire prorata (sauf si salaire complet coché)
        salaire_base = float(emp["salaire_base"])
        if emp.get("salaire_complet_valide"):
            salaire_prorata = salaire_base
        else:
            salaire_prorata = salaire_base * (total_jours / jours_ouvres) if jours_ouvres > 0 else 0

        # Mouvements
        mvt_emp = [m for m in mvt_data if m["employe_id"] == emp["id"]]
        avances = sum(float(m["montant"]) for m in mvt_emp if m["type"] == "avance")
        primes = sum(float(m["montant"]) for m in mvt_emp if m["type"] == "prime")
        penalites = sum(float(m["montant"]) for m in mvt_emp if m["type"] == "penalite")

        net = salaire_prorata + primes - avances - penalites
        total_a_payer += net

        lignes.append({
            "Employé": emp["nom"],
            "Salaire de base": salaire_base,
            "Jours": total_jours,
            "Prorata": round(salaire_prorata, 0),
            "Primes": primes,
            "Avances": avances,
            "Pénalités": penalites,
            "Net à payer": round(net, 0),
            "Salaire complet validé": emp.get("salaire_complet_valide", False),
            "id": emp["id"]
        })

    st.info(f"**Somme totale à verser pour le mois : {total_a_payer:,.0f} F**")

    df = pd.DataFrame(lignes)
    
    # Affichage avec case à cocher
    st.markdown("Cochez la case pour valider le salaire complet (sans prorata) :")
    for i, row in df.iterrows():
        c1, c2, c3, c4, c5, c6, c7, c8 = st.columns([1.5, 1.5, 1, 1, 1, 1, 1, 1.5])
        c1.write(f"**{row['Employé']}**")
        c2.write(f"Base: {row['Salaire de base']:,.0f} F")
        c3.write(f"Jours: {row['Jours']}")
        c4.write(f"Prorata: {row['Prorata']:,.0f} F")
        c5.write(f"Primes: +{row['Primes']:,.0f} F")
        c6.write(f"Avances: -{row['Avances']:,.0f} F")
        c7.write(f"Pénalités: -{row['Pénalités']:,.0f} F")
        c8.write(f"**Net: {row['Net à payer']:,.0f} F**")
        
        # Case à cocher
        if st.checkbox("Salaire complet validé", value=row["Salaire complet validé"], key=f"chk_{row['id']}"):
            if not row["Salaire complet validé"]:
                conn.table("employes").update({"salaire_complet_valide": True}).eq("id", row["id"]).execute()
                st.rerun()
        else:
            if row["Salaire complet validé"]:
                conn.table("employes").update({"salaire_complet_valide": False}).eq("id", row["id"]).execute()
                st.rerun()
        st.markdown("---")

# ============================================================
# Fonction principale
# ============================================================
def afficher():
    st.header("👥 Espace Employés")
    tab1, tab2, tab3 = st.tabs(["📋 Émargement", "💰 Mouvements (Avances/Primes)", "💵 Charge Salariale"])
    with tab1: onglet_emargement()
    with tab2: onglet_mouvements()
    with tab3: onglet_recap_mois()