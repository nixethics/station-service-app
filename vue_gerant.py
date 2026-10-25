import streamlit as st
import pandas as pd
from datetime import date, timedelta
from utils import conn

def get_initiales():
    u = st.session_state.get("utilisateur", {})
    nom = u.get("nom", "Inconnu") if u else "Inconnu"
    return "".join([p[0] for p in nom.split()]).upper()[:3]

# ============================================================
# FONCTION UTILITAIRE : CALCUL DU BILAN POUR UNE PÉRIODE
# ============================================================
def calculer_bilan_periode(debut, fin):
    jours_periode = (fin - debut).days + 1
    if jours_periode <= 0: return {}

    # 1. RECETTES
    res_v = conn.table("mouvements_journaliers").select("recette").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
    recettes = sum(float(r["recette"]) for r in res_v.data) if res_v.data else 0

    # 1.5 ACHATS DE CARBURANT
    res_a = conn.table("achats").select("montant").eq("type_operation", "reception").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
    total_achats = sum(float(a["montant"]) for a in res_a.data) if res_a.data else 0

    # 2. CHARGES SAISIES (Fixes et Variables)
    res_c = conn.table("charges").select("*").lte("date_debut", fin.isoformat()).execute()
    total_fixes_manuelles = 0
    total_vars = 0
    
    for c in res_c.data:
        if c["type"] == "fixe":
            if "salaire" in c["libelle"].lower(): continue
            if c.get("date_fin") is None or c["date_fin"] >= debut.isoformat():
                total_fixes_manuelles += float(c["montant"])
        elif c["type"] == "variable":
            if debut.isoformat() <= c["date_debut"] <= fin.isoformat():
                total_vars += float(c["montant"])

    # 3. SALAIRES (Uniquement s'il y a des émargements)
    jours_ouvres = sum(1 for d in (debut + timedelta(days=i) for i in range(jours_periode)) if d.weekday() < 5)
    
    res_em_check = (conn.table("emargements").select("id").gte("date", debut.isoformat()).lte("date", fin.isoformat()).limit(1).execute())

    total_salaires = 0
    if res_em_check.data:
        res_emp = conn.table("employes").select("*").eq("actif", True).execute()
        res_em = conn.table("emargements").select("*").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
        
        for emp in res_emp.data:
            em_emp = [e for e in (res_em.data or []) if e["employe_id"] == emp["id"]]
            jc = sum(1 for e in em_emp if e["type_journee"] == "journee")
            dj = sum(1 for e in em_emp if e["type_journee"] == "demi")
            total_jours = jc + (dj * 0.5)
            
            salaire_base = float(emp["salaire_base"])
            if emp.get("salaire_complet_valide"):
                salaire_prorata = salaire_base
            else:
                salaire_prorata = salaire_base * (total_jours / jours_ouvres) if jours_ouvres > 0 else 0
            total_salaires += salaire_prorata

    # 4. MOUVEMENTS EMPLOYÉS (Primes, Avances, Pénalités)
    res_mvt = conn.table("mouvements_employes").select("type, montant").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
    total_avances = sum(float(m["montant"]) for m in (res_mvt.data or []) if m["type"] == "avance")
    total_primes = sum(float(m["montant"]) for m in (res_mvt.data or []) if m["type"] == "prime")
    total_penalites = sum(float(m["montant"]) for m in (res_mvt.data or []) if m["type"] == "penalite")

    # 5. REMBOURSEMENTS
    res_cred = conn.table("credits").select("mensualite").execute()
    total_mensualites = sum(float(c["mensualite"]) for c in res_cred.data) if res_cred.data else 0
    
    import calendar
    jours_dans_le_mois = calendar.monthrange(fin.year, fin.month)[1]
    total_remboursements = total_mensualites * (jours_periode / jours_dans_le_mois)

    # CALCUL FINAL
    depenses_fixes = total_fixes_manuelles + total_salaires + total_remboursements + total_primes - total_avances - total_penalites
    depenses_totales = total_achats + depenses_fixes + total_vars
    benefice = recettes - depenses_totales

    return {
        "recettes": recettes, "depenses_totales": depenses_totales,
        "depenses_fixes": depenses_fixes, "depenses_vars": total_vars,
        "benefice": benefice, "salaires": total_salaires,
        "remboursements": total_remboursements
    }

    
# ============================================================
# ONGLET 1 — SYNTHÈSE (DASHBOARD)
# ============================================================
def onglet_synthese():
    st.subheader("🏠 Tableau de bord - Synthèse")
    st.caption("Vue d'ensemble des performances de la station.")

    today = date.today()
    debut_mois_actuel = today.replace(day=1)
    
    fin_mois_precedent = debut_mois_actuel - timedelta(days=1)
    debut_mois_precedent = fin_mois_precedent.replace(day=1)

    bilan_actuel = calculer_bilan_periode(debut_mois_actuel, today)
    bilan_precedent = calculer_bilan_periode(debut_mois_precedent, fin_mois_precedent)

    st.markdown("### 💰 Finances")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Bénéfice (Mois en cours)", f"{bilan_actuel.get('benefice', 0):,.0f} F")
    
    delta_benef = bilan_actuel.get('benefice', 0) - bilan_precedent.get('benefice', 0)
    c2.metric("Bénéfice (Mois passé)", f"{bilan_precedent.get('benefice', 0):,.0f} F", 
              delta=f"{delta_benef:,.0f} F vs passé", delta_color="normal")
    
    deficit_passe = bilan_precedent.get('benefice', 0) if bilan_precedent.get('benefice', 0) < 0 else 0
    c3.metric("Déficit (Mois passé)", f"{deficit_passe:,.0f} F", delta_color="inverse")
    
    c4.metric("Recettes (Mois en cours)", f"{bilan_actuel.get('recettes', 0):,.0f} F")

    st.markdown("---")

    st.markdown("### ⚠️ Alertes Opérationnelles")
    
    res_emp = conn.table("employes").select("id").eq("actif", True).execute()
    nb_employes = len(res_emp.data) if res_emp.data else 0
    
    res_em = conn.table("emargements").select("employe_id").gte("date", debut_mois_actuel.isoformat()).lte("date", today.isoformat()).execute()
    
    jours_ouvres = sum(1 for d in (debut_mois_actuel + timedelta(days=i) for i in range((today - debut_mois_actuel).days + 1)) if d.weekday() < 5)
    presences_theoriques = nb_employes * jours_ouvres
    presences_reelles = len(res_em.data) if res_em.data else 0
    absences = presences_theoriques - presences_reelles

    res_cuves = conn.table("mouvements_journaliers").select("date, perte").gte("date", debut_mois_actuel.isoformat()).lte("date", today.isoformat()).execute()
    pertes_data = [c for c in (res_cuves.data or []) if c.get("perte") is not None and c["perte"] < 0]
    nb_erreurs_cuves = len(pertes_data)
    total_litres_perdus = sum(abs(float(c["perte"])) for c in pertes_data)

    c1, c2, c3 = st.columns(3)
    c1.metric("Absences (Mois en cours)", f"{absences} jours-homme")
    c2.metric("Erreurs de Cuves", f"{nb_erreurs_cuves} cas")
    c3.metric("Litres Perdus", f"{total_litres_perdus:,.0f} L")

    st.markdown("---")

    st.markdown("### 📈 Évolution sur 6 mois")
    
    labels = []
    recettes_hist = []
    depenses_hist = []
    
    for i in range(5, -1, -1):
        m = today.month - i
        y = today.year
        while m <= 0:
            m += 12
            y -= 1
        d_debut = date(y, m, 1)
        if m == 12: d_fin = date(y+1, 1, 1) - timedelta(days=1)
        else: d_fin = date(y, m+1, 1) - timedelta(days=1)
        
        if d_fin > today: d_fin = today
        
        b = calculer_bilan_periode(d_debut, d_fin)
        labels.append(d_debut.strftime("%b %y"))
        recettes_hist.append(b.get("recettes", 0))
        depenses_hist.append(b.get("depenses_totales", 0))

    df_chart = pd.DataFrame({
        "Recettes": recettes_hist,
        "Dépenses": depenses_hist
    }, index=labels)
    
    st.bar_chart(df_chart)


# ============================================================
# ONGLET 2 — VENTES & ANALYSES
# ============================================================
def onglet_ventes():
    st.subheader("📊 Ventes & Analyses")
    col1, col2 = st.columns(2)
    with col1: debut = st.date_input("Du", value=date.today() - timedelta(days=7), key="pomp_debut")
    with col2: fin = st.date_input("Au", value=date.today(), key="pomp_fin")

    result = (conn.table("ventes_pompe").select("*")
              .gte("horodatage", f"{debut.isoformat()}T00:00:00")
              .lte("horodatage", f"{fin.isoformat()}T23:59:59")
              .execute())

    if not result.data:
        st.info("Aucune vente sur cette période.")
        return

    df = pd.DataFrame(result.data)
    df["horodatage"] = pd.to_datetime(df["horodatage"])
    df["jour"] = df["horodatage"].dt.date
    carburants = {c["id"]: c["nom"] for c in conn.table("carburants").select("id,nom").execute().data}
    df["carburant"] = df["carburant_id"].map(carburants)

    c1, c2, c3 = st.columns(3)
    c1.metric("Litres vendus", f"{df['litres'].sum():,.0f} L")
    c2.metric("Chiffre d'affaires", f"{df['montant'].sum():,.0f} F")
    c3.metric("Nb Transactions", len(df))

    par_jour = df.groupby("jour").agg(litres=("litres", "sum"), recette=("montant", "sum")).reset_index()
    st.line_chart(par_jour.set_index("jour")[["litres", "recette"]])

    st.markdown("**Détail par carburant**")
    st.dataframe(df.groupby("carburant").agg(nb_ventes=("id", "count"), litres=("litres", "sum"), recette=("montant", "sum")), use_container_width=True)

    st.markdown("**Détail par pompe**")
    if "pompe" in df.columns and df["pompe"].notna().any():
        df["pompe"] = df["pompe"].fillna(0).astype(int)
        st.dataframe(df.groupby("pompe").agg(nb_ventes=("id", "count"), litres=("litres", "sum"), recette=("montant", "sum")), use_container_width=True)


# ============================================================
# ONGLET 3 — BILANS VALIDÉS
# ============================================================
def onglet_bilans():
    st.subheader("⚖️ Historique des Bilans")
    res_b = conn.table("bilans_mensuels").select("*").order("date_generation", desc=True).execute()
    
    if not res_b.data:
        st.info("Aucun bilan validé pour l'instant.")
        return
        
    for b in res_b.data:
        with st.expander(f"Bilan de {b['mois']} (généré le {b['date_generation'][:10]}) - Par {b.get('saisi_par', '?')}"):
            c1, c2, c3 = st.columns(3)
            c1.metric("Recettes", f"{b['total_recettes']:,.0f} F")
            c2.metric("Dépenses", f"{b['total_charges_fixes'] + b['total_charges_variables'] + b['total_salaires'] + b['total_remboursements']:,.0f} F")
            
            if b['benefice_net'] >= 0:
                c3.metric("Bénéfice", f"{b['benefice_net']:,.0f} F")
            else:
                c3.metric("Perte", f"{b['benefice_net']:,.0f} F")
            st.json(b["details_json"])


# ============================================================
# ONGLET 4 — CHARGES
# ============================================================
def onglet_charges():
    st.subheader("💰 Analyse des Charges")
    
    mois = st.date_input("Mois", value=date.today(), key="gerant_charges_mois")
    debut = mois.replace(day=1)
    fin = (debut + timedelta(days=32)).replace(day=1) - timedelta(days=1)

    res = conn.table("charges").select("*").lte("date_debut", fin.isoformat()).execute()
    
    if not res.data:
        st.info("Aucune charge enregistrée pour ce mois.")
        return

    charges_fixes = []
    charges_vars = []

    for c in res.data:
        if c.get("date_fin") is None or c["date_fin"] >= debut.isoformat():
            if c["type"] == "fixe":
                charges_fixes.append(c)
            elif c["type"] == "variable" and debut.isoformat() <= c["date_debut"] <= fin.isoformat():
                charges_vars.append(c)

    c1, c2 = st.columns(2)
    c1.metric("Total Charges Fixes", f"{sum(float(c['montant']) for c in charges_fixes):,.0f} F")
    c2.metric("Total Charges Variables", f"{sum(float(c['montant']) for c in charges_vars):,.0f} F")

    if charges_fixes:
        st.markdown("#### 🔒 Détail des charges fixes")
        df_f = pd.DataFrame(charges_fixes)[["libelle", "montant", "date_debut", "date_fin"]]
        st.dataframe(df_f.rename(columns={"libelle": "Libellé", "montant": "Montant (F)", "date_debut": "Début", "date_fin": "Fin"}), use_container_width=True, hide_index=True)

    if charges_vars:
        st.markdown("#### 🔄 Détail des charges variables")
        df_v = pd.DataFrame(charges_vars)[["libelle", "montant", "date_debut"]]
        st.dataframe(df_v.rename(columns={"libelle": "Libellé", "montant": "Montant (F)", "date_debut": "Date"}), use_container_width=True, hide_index=True)


# ============================================================
# ONGLET 5 — EMPLOYÉS
# ============================================================
def onglet_employes():
    st.subheader("👥 Suivi des Employés")
    
    today = date.today()
    debut_mois = today.replace(day=1)
    
    res_emp = conn.table("employes").select("*").eq("actif", True).execute()
    res_em = conn.table("emargements").select("*").gte("date", debut_mois.isoformat()).lte("date", today.isoformat()).execute()
    
    if not res_emp.data:
        st.info("Aucun employé actif.")
        return

    st.markdown("### Absences (Mois en cours)")
    
    lignes = []
    for emp in res_emp.data:
        em_emp = [e for e in (res_em.data or []) if e["employe_id"] == emp["id"]]
        jc = sum(1 for e in em_emp if e["type_journee"] == "journee")
        dj = sum(1 for e in em_emp if e["type_journee"] == "demi")
        total_jours = jc + (dj * 0.5)
        
        jours_ouvres = sum(1 for d in (debut_mois + timedelta(days=i) for i in range((today - debut_mois).days + 1)) if d.weekday() < 5)
        absences = jours_ouvres - total_jours
        
        lignes.append({
            "Employé": emp["nom"],
            "Salaire Base": emp["salaire_base"],
            "Présences": total_jours,
            "Absences": absences,
            "Salaire complet coché": emp.get("salaire_complet_valide", False)
        })
        
    df = pd.DataFrame(lignes)
    st.dataframe(df, use_container_width=True, hide_index=True)


# ============================================================
# ONGLET 6 — COMPARATIF
# ============================================================
def onglet_comparatif():
    st.subheader("🔍 Comparatif Pompistes vs Comptable")
    col1, col2 = st.columns(2)
    with col1: debut = st.date_input("Du", value=date.today() - timedelta(days=7), key="comp_debut")
    with col2: fin = st.date_input("Au", value=date.today(), key="comp_fin")

    res_p = conn.table("ventes_pompe").select("*").gte("horodatage", f"{debut.isoformat()}T00:00:00").lte("horodatage", f"{fin.isoformat()}T23:59:59").execute()
    df_p = pd.DataFrame(res_p.data) if res_p.data else pd.DataFrame()

    res_c = conn.table("mouvements_journaliers").select("*").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
    df_c = pd.DataFrame(res_c.data) if res_c.data else pd.DataFrame()

    litres_pompiste = df_p["litres"].sum() if not df_p.empty else 0
    recette_pompiste = df_p["montant"].sum() if not df_p.empty else 0
    litres_comptable = df_c["ventes"].sum() if not df_c.empty else 0
    recette_comptable = df_c["recette"].sum() if not df_c.empty else 0

    col1, col2, col3 = st.columns(3)
    col1.metric("Litres — Pompistes", f"{litres_pompiste:,.0f} L")
    col2.metric("Litres — Comptable", f"{litres_comptable:,.0f} L")
    delta_l = litres_comptable - litres_pompiste
    col3.metric("Écart litres", f"{delta_l:,.0f} L")

    col1, col2, col3 = st.columns(3)
    col1.metric("Recette — Pompistes", f"{recette_pompiste:,.0f} F")
    col2.metric("Recette — Comptable", f"{recette_comptable:,.0f} F")
    delta_r = recette_comptable - recette_pompiste
    col3.metric("Écart recette", f"{delta_r:,.0f} F")

    if not df_p.empty and not df_c.empty:
        df_p["jour"] = pd.to_datetime(df_p["horodatage"]).dt.date
        par_jour_p = df_p.groupby("jour").agg(litres_pompiste=("litres", "sum"), recette_pompiste=("montant", "sum")).reset_index()
        df_c["jour"] = pd.to_datetime(df_c["date"]).dt.date
        par_jour_c = df_c.groupby("jour").agg(litres_comptable=("ventes", "sum"), recette_comptable=("recette", "sum")).reset_index()
        merge = pd.merge(par_jour_p, par_jour_c, on="jour", how="outer").fillna(0)
        st.dataframe(merge, use_container_width=True)


# ============================================================
# FONCTION PRINCIPALE
# ============================================================
def afficher():
    st.header("📊 Tableau de bord (Gérant)")

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "🏠 Synthèse",
        "📊 Ventes & Analyses",
        "⚖️ Bilans Validés",
        "💰 Charges",
        "👥 Employés",
        "🔍 Comparatif",
    ])
    
    with tab1: onglet_synthese()
    with tab2: onglet_ventes()
    with tab3: onglet_bilans()
    with tab4: onglet_charges()
    with tab5: onglet_employes()
    with tab6: onglet_comparatif()