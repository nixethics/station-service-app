import streamlit as st
import pandas as pd
from datetime import date, timedelta, datetime
import uuid
import calendar
import io
from PIL import Image
from utils import (
    get_stock_fin_veille,
    get_prix_au,
    get_carburants,
    sauvegarder_mouvement,
    log_audit,
    recalculer_cascade,
    conn,
)


def get_initiales():
    u = st.session_state.get("utilisateur", {})
    nom = u.get("nom", "Inconnu") if u else "Inconnu"
    return "".join([p[0] for p in nom.split()]).upper()[:3]


def compress_image(file, max_size=(1200, 1200), quality=75):
    """Compresse une image pour économiser l'espace de stockage"""
    try:
        img = Image.open(file)
        img.thumbnail(max_size, Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        img.convert('RGB').save(buffer, format='JPEG', quality=quality)
        return buffer.getvalue()
    except Exception:
        return file.read()


# ============================================================
# Onglet 1 — Saisie du jour
# ============================================================
def onglet_saisie_jour():
    st.subheader("Saisie du jour")
    jour = st.date_input("Date", value=date.today(), key="saisie_jour")
    initiales = get_initiales()
    carburants = get_carburants()
    saisies = []

    # Récupérer la saisie existante pour ce jour (si elle existe)
    existante = (conn.table("mouvements_journaliers")
                 .select("*")
                 .eq("date", jour.isoformat())
                 .execute())
    existante_par_carb = {m["carburant_id"]: m for m in (existante.data or [])}

    for c in carburants:
        st.markdown(f"### {c['nom']}")

        stock_debut_auto, date_source, stock_reel_veille = get_stock_fin_veille(c["id"], jour)
        prix = get_prix_au(c["id"], jour)
        
          # 2. ⚠️ BONUS ICI — alerte anomalie de la veille (AVANT le if deja_saisi)
        if stock_reel_veille < 0:
            st.error(
                f"⚠️ **Anomalie de stock hier** : {abs(stock_reel_veille):,.0f} L manquants "
                f"(stock réel : {stock_reel_veille:,.0f} L). "
                f"Reporté à **0 L** aujourd'hui."
            )

        # Si une saisie existe déjà pour ce jour, on utilise sa valeur verrouillée (Option A)
        deja_saisi = existante_par_carb.get(c["id"])
        if deja_saisi:
            stock_debut = float(deja_saisi["stock_debut"])
            verrouille = True
        else:
            stock_debut = stock_debut_auto
            verrouille = False

        # Affichage de la provenance du stock
        if deja_saisi:
            st.caption(f"Stock début verrouillé (saisie existante) : {stock_debut:.0f} L")
        elif date_source:
            st.caption(f"Stock début repris du **{pd.to_datetime(date_source).strftime('%d/%m/%Y')}** : {stock_debut:.0f} L")
        else:
            st.caption(f"Aucune saisie antérieure — stock début : {stock_debut:.0f} L")

        # Bouton de recalcul (uniquement si le jour est déjà saisi)
        if deja_saisi:
            if st.button(f"🔄 Recalculer depuis la veille", key=f"recalc_{c['id']}_{jour.isoformat()}"):
                nouveau_stock, _, _ = get_stock_fin_veille(c["id"], jour)
                nouvelles_entrees = float(deja_saisi["entrees"])
                nouvelles_ventes = float(deja_saisi["ventes"])
                nouveau_stock_fin = nouveau_stock + nouvelles_entrees - nouvelles_ventes
                conn.table("mouvements_journaliers").update({
                    "stock_debut": nouveau_stock,
                    "stock_fin": nouveau_stock_fin,
                }).eq("id", deja_saisi["id"]).execute()
                log_audit(
                    get_initiales(),
                    "mouvements_journaliers",
                    deja_saisi["id"],
                    "modification",
                    {"stock_debut": stock_debut, "stock_fin": float(deja_saisi["stock_fin"])},
                    {"stock_debut": nouveau_stock, "stock_fin": nouveau_stock_fin},
                )
                st.success(f"Stock début mis à jour : {nouveau_stock:.0f} L → Stock fin : {nouveau_stock_fin:.0f} L")
                st.rerun()

        # Champ stock début (désactivé si déjà saisi)
        if verrouille:
            st.info(f"🔒 Stock début verrouillé : **{stock_debut:.0f} L**")
            stock_debut = st.number_input(
                f"Stock début {c['nom']} (L)",
                step=1.0,
                value=float(stock_debut),
                key=f"sd_{c['id']}_{jour.isoformat()}",
                disabled=True,
            )
        else:
            stock_debut = st.number_input(
                f"Stock début {c['nom']} (L)",
                min_value=0.0, step=1.0,
                value=float(stock_debut),
                key=f"sd_{c['id']}_{jour.isoformat()}",
            )

        st.caption(f"Prix du jour : {prix:.0f} F/L")

        col1, col2, col3 = st.columns(3)
        with col1:
            entrees = st.number_input(f"Entrées {c['nom']} (L)", min_value=0.0, step=1.0, key=f"e_{c['id']}")
        with col2:
            ventes = st.number_input(f"Ventes {c['nom']} (L)", min_value=0.0, step=1.0, key=f"v_{c['id']}")
        with col3:
            jauge = st.number_input(f"Jauge réelle {c['nom']} (L)", min_value=0.0, step=1.0, key=f"j_{c['id']}")

        stock_fin = stock_debut + entrees - ventes
        recette_attendue = ventes * prix
        perte = (jauge - stock_fin) if jauge > 0 else None

        st.markdown("**Recette**")
        col_a, col_b = st.columns(2)
        with col_a:
            st.metric("Recette attendue", f"{recette_attendue:,.0f} F")
        with col_b:
            montant_reel = st.number_input(f"Montant réel reçu ({c['nom']})", min_value=0.0, step=100.0, key=f"mr_{c['id']}")

        if montant_reel > 0:
            ecart = montant_reel - recette_attendue
            if abs(ecart) < 1:
                st.success(f"✅ Caisse conforme")
            elif ecart < 0:
                st.error(f"⚠️ Manque en caisse : {ecart:,.0f} F")
            else:
                st.warning(f"⚠️ Excédent : +{ecart:,.0f} F")

        c1, c2, c3 = st.columns(3)
        c1.metric("Stock fin", f"{stock_fin:.0f} L")
        c2.metric("Recette attendue", f"{recette_attendue:,.0f} F")
        if perte is not None:
            if perte < 0:
                c3.error(f"⚠️ Perte : {perte:.0f} L")
            else:
                c3.success(f"Écart : +{perte:.0f} L")

        saisies.append({
            "carburant_id": c["id"], "stock_debut": stock_debut, "entrees": entrees,
            "ventes": ventes, "stock_fin": stock_fin, "prix_vente": prix,
            "recette": recette_attendue, "jauge_reelle": jauge if jauge > 0 else None,
            "perte": perte, "montant_reel_recu": montant_reel if montant_reel > 0 else None,
            "saisi_par": initiales,
        })
    # Avertissement si le jour existe déjà
    if existante.data and len(existante.data) > 0:
        st.warning(
            f"⚠️ Le **{jour.strftime('%d/%m/%Y')}** a déjà été saisi. "
            f"Enregistrer va écraser les anciennes valeurs et **recalculer en cascade** "
            f"tous les jours suivants déjà saisis."
        )

    if st.button("💾 Enregistrer le jour", type="primary", key="btn_saisie"):
        # 1. Sauvegarder le jour J
        for s in saisies:
            s["date"] = jour.isoformat()
            sauvegarder_mouvement(s)

        # 2. Recalculer en cascade tous les jours suivants
        total_updated = 0
        detail_par_carb = []
        for s in saisies:
            n = recalculer_cascade(s["carburant_id"], jour.isoformat(), initiales)
            if n > 0:
                total_updated += n
                carb_nom = next(
                    (c["nom"] for c in carburants if c["id"] == s["carburant_id"]), "?"
                )
                detail_par_carb.append(f"{carb_nom} : {n} jour(s)")

        # 3. Message de succès
        st.success("Journée enregistrée ✅")
        if total_updated > 0:
            st.info(
                f"🔄 **Recalcul en cascade** : {total_updated} mouvement(s) suivants mis à jour.\n\n"
                + "\n".join(f"- {d}" for d in detail_par_carb)
            )
        st.balloons()


# ============================================================
# Onglet 2 — Totaux mensuels
# ============================================================
def onglet_totaux_mensuels():
    st.subheader("📅 Totaux mensuels")
    mois_options = []
    today = date.today()
    for i in range(12):
        m = today.month - i
        y = today.year
        while m <= 0:
            m += 12
            y -= 1
        mois_options.append(date(y, m, 1))

    mois = st.selectbox("Mois", mois_options, format_func=lambda d: d.strftime("%B %Y"), key="mois_totaux")
    mois_iso = mois.isoformat()
    if mois.month == 12:
        fin_mois = date(mois.year + 1, 1, 1) - timedelta(days=1)
    else:
        fin_mois = date(mois.year, mois.month + 1, 1) - timedelta(days=1)

    df_c = pd.DataFrame(conn.table("mouvements_journaliers").select("*").gte("date", mois_iso).lte("date", fin_mois.isoformat()).execute().data)
    carburants = {c["id"]: c["nom"] for c in get_carburants()}

    if not df_c.empty:
        df_c["carburant"] = df_c["carburant_id"].map(carburants)
        recap = df_c.groupby("carburant").agg(litres=("ventes", "sum"), recette=("recette", "sum"), reel=("montant_reel_recu", lambda x: x.fillna(0).sum()))
        recap["ecart_caisse"] = recap["reel"] - recap["recette"]
        st.dataframe(recap, use_container_width=True)
        c1, c2, c3 = st.columns(3)
        c1.metric("Litres", f"{recap['litres'].sum():,.0f} L")
        c2.metric("Recette attendue", f"{recap['recette'].sum():,.0f} F")
        c3.metric("Recette réelle", f"{recap['reel'].sum():,.0f} F")


# ============================================================
# Onglet 3 — Charges
# ============================================================
def onglet_charges():
    st.subheader("💰 Gestion des Charges")

    if "edit_charge_id" not in st.session_state:
        st.session_state.edit_charge_id = None

    tab_fixes, tab_variables, tab_salaires = st.tabs([
        "🔒 Charges Fixes",
        "🔄 Charges Variables",
        "💼 Charge Salariale"
    ])

    def afficher_liste_existante(type_charge):
        res = conn.table("charges").select("*").eq("type", type_charge).order("date_debut", desc=True).execute()
        if not res.data:
            st.info(f"Aucune charge {type_charge} enregistrée.")
            return
        for c in res.data:
            if st.session_state.edit_charge_id == c["id"]:
                with st.form(f"edit_form_{c['id']}"):
                    st.markdown(f"**Modifier : {c['libelle']}**")
                    col1, col2, col3, col4 = st.columns([2, 1.5, 1.5, 1.5])
                    new_lib = col1.text_input("Libellé", value=c["libelle"], key=f"el_{c['id']}")
                    new_mont = col2.number_input("Montant", value=float(c["montant"]), min_value=0.0, key=f"em_{c['id']}")
                    new_dd = col3.date_input("Début", value=pd.to_datetime(c["date_debut"]).date(), key=f"edd_{c['id']}")
                    date_fin_val = pd.to_datetime(c["date_fin"]).date() if c.get("date_fin") else None
                    new_df = col4.date_input("Fin (optionnel)", value=date_fin_val, key=f"edf_{c['id']}")

                    col_save, col_cancel = st.columns(2)
                    if col_save.form_submit_button("💾 Enregistrer", use_container_width=True):
                        conn.table("charges").update({
                            "libelle": new_lib, "montant": new_mont,
                            "date_debut": new_dd.isoformat(),
                            "date_fin": new_df.isoformat() if new_df else None,
                        }).eq("id", c["id"]).execute()
                        st.session_state.edit_charge_id = None
                        st.success("Modifié ✅")
                        st.rerun()
                    if col_cancel.form_submit_button("❌ Annuler", use_container_width=True):
                        st.session_state.edit_charge_id = None
                        st.rerun()
            else:
                col1, col2, col3, col4, col5, col6 = st.columns([2, 1.5, 1.5, 1.5, 0.5, 0.5])
                col1.write(f"**{c['libelle']}**")
                col2.write(f"{float(c['montant']):,.0f} F")
                col3.write(str(c["date_debut"]))
                col4.write(str(c["date_fin"]) if c.get("date_fin") else "Permanent")
                if col5.button("✏️", key=f"btn_edit_{c['id']}"):
                    st.session_state.edit_charge_id = c["id"]
                    st.rerun()
                if col6.button("🗑️", key=f"btn_del_{c['id']}"):
                    conn.table("charges").delete().eq("id", c["id"]).execute()
                    st.success("Supprimé ✅")
                    st.rerun()

    with tab_fixes:
        if "fixes_lignes" not in st.session_state:
            st.session_state.fixes_lignes = []

        st.markdown("### ➕ Ajouter des charges fixes")
        for i, ligne in enumerate(st.session_state.fixes_lignes):
            with st.container(border=True):
                c1, c2, c3, c4, c5 = st.columns([2, 1.5, 1.5, 1.5, 0.5])
                ligne["libelle"] = c1.text_input("Libellé", value=ligne.get("libelle", ""), key=f"flib_{i}")
                ligne["montant"] = c2.number_input("Montant (F)", min_value=0.0, step=1000.0, value=ligne.get("montant", 0.0), key=f"fmont_{i}")
                ligne["date_debut"] = c3.date_input("Début", value=ligne.get("date_debut", date.today()), key=f"fdd_{i}")
                ligne["date_fin"] = c4.date_input("Fin (ou laisser vide)", value=ligne.get("date_fin", None), key=f"fdf_{i}")
                if c5.button("🗑️", key=f"fdel_{i}"):
                    st.session_state.fixes_lignes.pop(i)
                    st.rerun()

        col_add, col_save = st.columns(2)
        with col_add:
            if st.button("➕ Ajouter une ligne fixe", use_container_width=True, key="add_fixe"):
                st.session_state.fixes_lignes.append({"libelle": "", "montant": 0.0, "date_debut": date.today(), "date_fin": None})
                st.rerun()
        with col_save:
            if st.button("💾 Enregistrer les fixes", type="primary", use_container_width=True, key="save_fixe",
                         disabled=len(st.session_state.fixes_lignes) == 0):
                succes = 0
                for l in st.session_state.fixes_lignes:
                    if l["libelle"] and l["montant"] > 0:
                        try:
                            conn.table("charges").insert({
                                "mois": l["date_debut"].replace(day=1).isoformat(),
                                "type": "fixe", "libelle": l["libelle"], "montant": l["montant"],
                                "date_debut": l["date_debut"].isoformat(),
                                "date_fin": l["date_fin"].isoformat() if l["date_fin"] else None,
                                "saisi_par": get_initiales()
                            }).execute()
                            succes += 1
                        except Exception as e:
                            st.error(f"Erreur : {e}")
                if succes > 0:
                    st.success(f"{succes} charge(s) ajoutée(s) ✅")
                    st.session_state.fixes_lignes = []
                    st.rerun()

        st.markdown("---")
        st.markdown("### 📋 Tableau des charges fixes")
        afficher_liste_existante("fixe")

    with tab_variables:
        if "vars_lignes" not in st.session_state:
            st.session_state.vars_lignes = []

        st.markdown("### ➕ Ajouter des charges variables")
        for i, ligne in enumerate(st.session_state.vars_lignes):
            with st.container(border=True):
                c1, c2, c3, c4 = st.columns([2, 1.5, 1.5, 0.5])
                ligne["libelle"] = c1.text_input("Libellé", value=ligne.get("libelle", ""), key=f"vlib_{i}")
                ligne["montant"] = c2.number_input("Montant (F)", min_value=0.0, step=1000.0, value=ligne.get("montant", 0.0), key=f"vmont_{i}")
                ligne["date"] = c3.date_input("Date", value=ligne.get("date", date.today()), key=f"vdate_{i}")
                if c4.button("🗑️", key=f"vdel_{i}"):
                    st.session_state.vars_lignes.pop(i)
                    st.rerun()

        col_add, col_save = st.columns(2)
        with col_add:
            if st.button("➕ Ajouter une ligne variable", use_container_width=True, key="add_var"):
                st.session_state.vars_lignes.append({"libelle": "", "montant": 0.0, "date": date.today()})
                st.rerun()
        with col_save:
            if st.button("💾 Enregistrer les variables", type="primary", use_container_width=True, key="save_var",
                         disabled=len(st.session_state.vars_lignes) == 0):
                succes = 0
                for l in st.session_state.vars_lignes:
                    if l["libelle"] and l["montant"] > 0:
                        try:
                            conn.table("charges").insert({
                                "mois": l["date"].replace(day=1).isoformat(),
                                "type": "variable", "libelle": l["libelle"], "montant": l["montant"],
                                "date_debut": l["date"].isoformat(), "date_fin": l["date"].isoformat(),
                                "saisi_par": get_initiales()
                            }).execute()
                            succes += 1
                        except Exception as e:
                            st.error(f"Erreur : {e}")
                if succes > 0:
                    st.success(f"{succes} charge(s) ajoutée(s) ✅")
                    st.session_state.vars_lignes = []
                    st.rerun()

        st.markdown("---")
        st.markdown("### 📋 Tableau des charges variables")
        afficher_liste_existante("variable")

    with tab_salaires:
        st.markdown("### 💼 Charge Salariale du mois")
        mois = st.date_input("Mois concerné", value=date.today(), key="charge_mois")
        debut = mois.replace(day=1)
        fin = (debut + timedelta(days=32)).replace(day=1) - timedelta(days=1)

        employes = conn.table("employes").select("*").eq("actif", True).execute().data
        if not employes:
            st.info("Aucun employé enregistré.")
        else:
            jours_ouvres = sum(1 for d in (debut + timedelta(days=i) for i in range((fin - debut).days + 1)) if d.weekday() < 5)
            res_em = conn.table("emargements").select("*").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
            res_mvt = conn.table("mouvements_employes").select("*").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()

            lignes = []
            total_a_payer = 0
            for emp in employes:
                em_emp = [e for e in (res_em.data or []) if e["employe_id"] == emp["id"]]
                jc = sum(1 for e in em_emp if e["type_journee"] == "journee")
                dj = sum(1 for e in em_emp if e["type_journee"] == "demi")
                total_jours = jc + (dj * 0.5)

                salaire_base = float(emp["salaire_base"])
                salaire_prorata = salaire_base if emp.get("salaire_complet_valide") else (salaire_base * (total_jours / jours_ouvres) if jours_ouvres > 0 else 0)

                mvt_emp = [m for m in (res_mvt.data or []) if m["employe_id"] == emp["id"]]
                avances = sum(float(m["montant"]) for m in mvt_emp if m["type"] == "avance")
                primes = sum(float(m["montant"]) for m in mvt_emp if m["type"] == "prime")
                penalites = sum(float(m["montant"]) for m in mvt_emp if m["type"] == "penalite")

                net = salaire_prorata + primes - avances - penalites
                total_a_payer += net
                lignes.append({"Employé": emp["nom"], "Salaire de base": salaire_base, "Prorata": salaire_prorata, "Primes": primes, "Avances": avances, "Pénalités": penalites, "Net à payer": net})

            st.info(f"**Total de la charge salariale pour le mois : {total_a_payer:,.0f} F**")
            st.dataframe(pd.DataFrame(lignes), use_container_width=True, hide_index=True)


# ============================================================
# Onglet 4 — Réceptions / Commandes
# ============================================================
def onglet_receptions_commandes():
    st.subheader("📦 Réceptions et Commandes")
    carburants = get_carburants()
    noms_carb = [c["nom"] for c in carburants]
    initiales = get_initiales()
    type_op = st.radio("Type d'opération", ["Réception (BL)", "Commande (BC)"], horizontal=True, key="type_op_global")

    if "achats_lignes" not in st.session_state:
        st.session_state.achats_lignes = []

    for i, ligne in enumerate(st.session_state.achats_lignes):
        with st.container(border=True):
            col1, col2, col3, col4, col5, col6 = st.columns([2, 1.5, 1.5, 1.5, 1.5, 0.5])
            with col1:
                ligne["carburant"] = st.selectbox("Carburant", noms_carb, index=noms_carb.index(ligne.get("carburant", "Essence")), key=f"carb_{i}")
            with col2:
                ligne["date"] = st.date_input("Date", value=ligne.get("date", date.today()), key=f"date_{i}")
            with col3:
                ligne["numero"] = st.text_input("N° BL/BC", value=ligne.get("numero", ""), key=f"num_{i}")
            with col4:
                ligne["quantite"] = st.number_input("Qté (L)", min_value=0.0, step=1.0, value=ligne.get("quantite", 0.0), key=f"qte_{i}")
            with col5:
                ligne["prix_unitaire"] = st.number_input("Prix (F/L)", min_value=0.0, step=10.0, value=ligne.get("prix_unitaire", 0.0), key=f"prix_{i}")
            with col6:
                if st.button("🗑️", key=f"del_ligne_{i}"):
                    st.session_state.achats_lignes.pop(i)
                    st.rerun()

            col_ch, col_doc = st.columns([2, 2])
            with col_ch:
                ligne["numero_cheque"] = st.text_input("N° chèque (opt)", value=ligne.get("numero_cheque", ""), key=f"cheque_{i}")
            with col_doc:
                ligne["document"] = st.file_uploader("Justificatif (PDF/JPG)", type=["pdf", "png", "jpg", "jpeg"], key=f"doc_{i}")

    st.markdown("---")
    col_add, col_save = st.columns(2)
    with col_add:
        if st.button("➕ Ajouter une ligne", use_container_width=True, key="add_ligne_achat"):
            st.session_state.achats_lignes.append({"carburant": "Essence", "date": date.today(), "numero": "", "quantite": 0.0, "prix_unitaire": 0.0, "numero_cheque": "", "document": None})
            st.rerun()
    with col_save:
        if st.button("💾 Enregistrer les lignes", type="primary", use_container_width=True, key="save_lignes_achat",
                     disabled=len(st.session_state.achats_lignes) == 0):
            succes = 0
            for ligne in st.session_state.achats_lignes:
                try:
                    document_url = None
                    if ligne.get("document"):
                        file = ligne["document"]
                        if file.type in ["image/jpeg", "image/png"]:
                            file_bytes = compress_image(file)
                            ext = "jpg"
                        else:
                            file_bytes = file.read()
                            ext = file.name.split(".")[-1]
                        file_name = f"achats/{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}.{ext}"
                        conn.storage.from_("justificatifs").upload(path=file_name, file=file_bytes)
                        document_url = conn.storage.from_("justificatifs").get_public_url(file_name)

                    c = next(x for x in carburants if x["nom"] == ligne["carburant"])
                    data = {
                        "date": ligne["date"].isoformat(), "carburant_id": c["id"],
                        "quantite": ligne["quantite"] if "Réception" in type_op else 0,
                        "quantite_commandee": ligne["quantite"] if "Commande" in type_op else None,
                        "prix_unitaire": ligne["prix_unitaire"], "montant": ligne["quantite"] * ligne["prix_unitaire"],
                        "numero_cheque": ligne["numero_cheque"] or None, "document_url": document_url,
                        "type_operation": "reception" if "Réception" in type_op else "commande", "saisi_par": initiales,
                    }
                    if "Réception" in type_op:
                        data["numero_bl"] = ligne["numero"] or None
                    else:
                        data["numero_bc"] = ligne["numero"] or None
                    conn.table("achats").insert(data).execute()
                    succes += 1
                except Exception as e:
                    st.error(f"Erreur : {e}")
            if succes > 0:
                st.success(f"{succes} ligne(s) enregistrée(s) ✅")
                st.session_state.achats_lignes = []
                st.rerun()


# ============================================================
# Onglet 5 — Bilan (3 sous-onglets)
# ============================================================
def onglet_bilan():
    st.subheader("⚖️ Bilan Comptable")

    tab_calcul, tab_journal, tab_achats = st.tabs([
        "🧮 Calcul du Bilan",
        "✍️ Saisie Journalière",
        "📦 Bilan Réceptions/Commandes"
    ])

    # --- SOUS-ONGLET 1 : CALCUL DU BILAN ---
    with tab_calcul:
        mode = st.radio("Mode de génération", ["Mois entier", "Période personnalisée"],
                        horizontal=True, key="bilan_mode")

        if mode == "Mois entier":
            mois = st.date_input("Sélectionnez le mois", value=date.today(), key="bilan_mois_entier")
            debut = mois.replace(day=1)
            if mois.month == 12:
                fin_mois = date(mois.year + 1, 1, 1) - timedelta(days=1)
            else:
                fin_mois = date(mois.year, mois.month + 1, 1) - timedelta(days=1)
            if fin_mois > date.today():
                st.warning("⚠️ Mois non terminé. Données partielles jusqu'à aujourd'hui.")
                fin = date.today()
            else:
                fin = fin_mois
        else:
            col1, col2 = st.columns(2)
            with col1:
                debut = st.date_input("Du", value=date.today().replace(day=1), key="bilan_debut")
            with col2:
                fin = st.date_input("Au", value=date.today(), key="bilan_fin")

        if st.button("🧮 Générer le Bilan", type="primary", use_container_width=True, key="btn_generer_bilan"):
            res_v = conn.table("mouvements_journaliers").select("recette").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
            total_recettes = sum(float(r["recette"]) for r in res_v.data) if res_v.data else 0

            res_a = conn.table("achats").select("montant").eq("type_operation", "reception").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
            total_achats = sum(float(a["montant"]) for a in res_a.data) if res_a.data else 0

            res_c = conn.table("charges").select("*").lte("date_debut", fin.isoformat()).execute()
            charges_fixes_liste = []
            charges_vars_liste = []
            for c in res_c.data:
                if c["type"] == "fixe":
                    if "salaire" in c["libelle"].lower(): continue
                    if c.get("date_fin") is None or c["date_fin"] >= debut.isoformat():
                        charges_fixes_liste.append(c)
                elif c["type"] == "variable":
                    if debut.isoformat() <= c["date_debut"] <= fin.isoformat():
                        charges_vars_liste.append(c)

            total_charges_fixes_manuelles = sum(float(c["montant"]) for c in charges_fixes_liste)
            total_charges_vars = sum(float(c["montant"]) for c in charges_vars_liste)

            jours_ouvres = sum(1 for d in (debut + timedelta(days=i) for i in range((fin - debut).days + 1)) if d.weekday() < 5)
            res_em_check = conn.table("emargements").select("id").gte("date", debut.isoformat()).lte("date", fin.isoformat()).limit(1).execute()

            total_salaires = 0
            detail_salaires = []
            if res_em_check.data:
                res_emp = conn.table("employes").select("*").eq("actif", True).execute()
                res_em = conn.table("emargements").select("*").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
                for emp in res_emp.data:
                    em_emp = [e for e in res_em.data if e["employe_id"] == emp["id"]]
                    jc = sum(1 for e in em_emp if e["type_journee"] == "journee")
                    dj = sum(1 for e in em_emp if e["type_journee"] == "demi")
                    total_jours = jc + (dj * 0.5)
                    salaire_base = float(emp["salaire_base"])
                    prorata = salaire_base if emp.get("salaire_complet_valide") else (salaire_base * (total_jours / jours_ouvres) if jours_ouvres > 0 else 0)
                    if prorata > 0:
                        detail_salaires.append({"nom": emp["nom"], "montant": prorata})
                    total_salaires += prorata

            res_mvt = conn.table("mouvements_employes").select("type, montant").gte("date", debut.isoformat()).lte("date", fin.isoformat()).execute()
            total_avances = sum(float(m["montant"]) for m in (res_mvt.data or []) if m["type"] == "avance")
            total_primes = sum(float(m["montant"]) for m in (res_mvt.data or []) if m["type"] == "prime")
            total_penalites = sum(float(m["montant"]) for m in (res_mvt.data or []) if m["type"] == "penalite")

            res_cred = conn.table("credits").select("nom_entite, mensualite").eq("archive", False).execute()
            total_mensualites = sum(float(c["mensualite"]) for c in res_cred.data if c.get("mensualite")) if res_cred.data else 0
            jours_dans_le_mois_fin = calendar.monthrange(fin.year, fin.month)[1]
            jours_periode = (fin - debut).days + 1
            ratio = jours_periode / jours_dans_le_mois_fin if jours_dans_le_mois_fin > 0 else 0
            total_remboursements = total_mensualites * ratio

            total_charges_fixes = total_charges_fixes_manuelles + total_salaires + total_remboursements + total_primes - total_avances - total_penalites
            total_depenses = total_achats + total_charges_fixes + total_charges_vars
            benefice_net = total_recettes - total_depenses

            st.session_state.bilan_actuel = {
                "debut": debut.isoformat(), "fin": fin.isoformat(),
                "label": debut.strftime("%B %Y") if mode == "Mois entier" else f"{debut.strftime('%d/%m/%Y')} au {fin.strftime('%d/%m/%Y')}",
                "recettes": total_recettes, "achats": total_achats,
                "charges_fixes": total_charges_fixes, "charges_vars": total_charges_vars,
                "salaires": total_salaires, "detail_salaires": detail_salaires,
                "avances": total_avances, "primes": total_primes, "penalites": total_penalites,
                "remboursements": total_remboursements, "benefice": benefice_net,
                "total_depenses": total_depenses, "detail_fixes": charges_fixes_liste,
                "detail_vars": charges_vars_liste, "detail_credits": res_cred.data, "ratio": ratio
            }

        if "bilan_actuel" in st.session_state:
            b = st.session_state.bilan_actuel
            st.markdown(f"### Résultats du Bilan : {b['label']}")
            c1, c2, c3 = st.columns(3)
            c1.metric("Recettes", f"{b['recettes']:,.0f} F")
            c2.metric("Dépenses Totales", f"{b['total_depenses']:,.0f} F")
            if b['benefice'] >= 0:
                c3.metric("💰 Bénéfice Net", f"{b['benefice']:,.0f} F")
            else:
                c3.metric("⚠️ Perte Nette", f"{b['benefice']:,.0f} F")

            st.markdown("---")
            st.markdown("#### 1. Achats de Carburant")
            st.write(f"- Total achats (Réceptions) : {b['achats']:,.0f} F")

            st.markdown("#### 2. Charges Fixes")
            for c in b["detail_fixes"]:
                st.write(f"- {c['libelle']} : {float(c['montant']):,.0f} F")
            for c in b["detail_credits"]:
                if c.get("mensualite"):
                    st.write(f"- Remboursement {c['nom_entite']} : {float(c['mensualite']) * b['ratio']:,.0f} F")
            if b['detail_salaires']:
                st.markdown(f"**- Salaires (Total : {b['salaires']:,.0f} F)**")
                for s in b['detail_salaires']:
                    st.write(f"  * {s['nom']} : {s['montant']:,.0f} F")
            if b['primes'] > 0: st.write(f"- Primes : +{b['primes']:,.0f} F")
            if b['avances'] > 0: st.write(f"- Avances : -{b['avances']:,.0f} F")
            if b['penalites'] > 0: st.write(f"- Pénalités : -{b['penalites']:,.0f} F")
            st.markdown(f"**Total Fixes : {b['charges_fixes']:,.0f} F**")

            st.markdown("#### 3. Charges Variables")
            if b['detail_vars']:
                for c in b['detail_vars']:
                    st.write(f"- {c['libelle']} : {float(c['montant']):,.0f} F")
                st.markdown(f"**Total Variables : {b['charges_vars']:,.0f} F**")
            else:
                st.write("Aucune charge variable.")

            st.markdown("---")
            with st.form("form_valide_bilan"):
                st.write("**Voulez-vous enregistrer ce bilan dans l'historique ?**")
                confirmer = st.checkbox("Oui, je confirme.")
                submit = st.form_submit_button("💾 Enregistrer le Bilan", type="primary", use_container_width=True)
                if submit and confirmer:
                    details = {
                        "achats": b["achats"], "detail_fixes": b["detail_fixes"],
                        "detail_credits": b["detail_credits"], "detail_salaires": b['detail_salaires'],
                        "detail_vars": b["detail_vars"], "salaires": b['salaires'],
                        "penalites": b['penalites'], "avances": b['avances'], "primes": b['primes'],
                    }
                    try:
                        conn.table("bilans_mensuels").insert({
                            "mois": b["label"], "total_recettes": b["recettes"],
                            "total_charges_fixes": b["charges_fixes"], "total_charges_variables": b["charges_vars"],
                            "total_salaires": b["salaires"], "total_remboursements": b["remboursements"],
                            "total_penalites": b["penalites"], "benefice_net": b["benefice"],
                            "details_json": details, "saisi_par": get_initiales()
                        }).execute()
                        st.success("Bilan enregistré ✅")
                        del st.session_state.bilan_actuel
                        st.rerun()
                    except Exception as e:
                        st.error(f"Erreur : {e}")

    # --- SOUS-ONGLET 2 : SAISIE JOURNALIÈRE ---
    with tab_journal:
        st.markdown("### Détail des mouvements (Saisie Journalière)")
        col1, col2 = st.columns(2)
        with col1:
            debut_j = st.date_input("Du", value=date.today().replace(day=1), key="j_debut")
        with col2:
            fin_j = st.date_input("Au", value=date.today(), key="j_fin")

        res_m = conn.table("mouvements_journaliers").select("*").gte("date", debut_j.isoformat()).lte("date", fin_j.isoformat()).order("date").execute()
        if res_m.data:
            df = pd.DataFrame(res_m.data)
            carburants = {c["id"]: c["nom"] for c in get_carburants()}
            df["Carburant"] = df["carburant_id"].map(carburants)
            df_affichage = df[["date", "Carburant", "stock_debut", "entrees", "ventes", "stock_fin", "prix_vente", "recette"]].rename(columns={
                "date": "Date", "stock_debut": "Stock Début", "entrees": "Entrées",
                "ventes": "Ventes (L)", "stock_fin": "Stock Fin", "prix_vente": "Prix/L", "recette": "Recette (F)"
            })
            st.dataframe(df_affichage, use_container_width=True, hide_index=True)
            c1, c2, c3 = st.columns(3)
            c1.metric("Total Litres Vendus", f"{df['ventes'].sum():,.0f} L")
            c2.metric("Total Entrées", f"{df['entrees'].sum():,.0f} L")
            c3.metric("Total Recettes", f"{df['recette'].sum():,.0f} F")
        else:
            st.info("Aucun mouvement pour cette période.")

    # --- SOUS-ONGLET 3 : BILAN RÉCEPTIONS/COMMANDES ---
    with tab_achats:
        st.markdown("### Détail des Réceptions et Commandes")

        col1, col2, col3, col4 = st.columns([1, 1, 1, 1.5])
        with col1:
            debut_ach = st.date_input("Du", value=date.today() - timedelta(days=90), key="a_debut")
        with col2:
            fin_ach = st.date_input("Au", value=date.today(), key="a_fin")
        with col3:
            filtre_type = st.selectbox("Type", ["Tous", "Réceptions", "Commandes"], key="a_filtre")
        with col4:
            recherche = st.text_input("🔍 Rechercher N° BL/BC",
                                       key="a_search",
                                       placeholder="Ex: BL215... ou BC121...")

        res_ach = conn.table("achats").select("*").gte("date", debut_ach.isoformat()).lte("date", fin_ach.isoformat()).order("date", desc=True).execute()

        if not res_ach.data:
            st.info("Aucun achat sur cette période.")
        else:
            df_a = pd.DataFrame(res_ach.data)
            carburants = {c["id"]: c["nom"] for c in get_carburants()}
            df_a["Carburant"] = df_a["carburant_id"].map(carburants)
            df_a["Type"] = df_a["type_operation"].map({"reception": "Réception", "commande": "Commande"})

            if filtre_type == "Réceptions":
                df_a = df_a[df_a["type_operation"] == "reception"]
            elif filtre_type == "Commandes":
                df_a = df_a[df_a["type_operation"] == "commande"]

            if recherche and recherche.strip():
                rech = recherche.strip().lower()
                masque = pd.Series([False] * len(df_a), index=df_a.index)
                if "numero_bl" in df_a.columns:
                    masque = masque | df_a["numero_bl"].fillna("").str.lower().str.contains(rech, na=False)
                if "numero_bc" in df_a.columns:
                    masque = masque | df_a["numero_bc"].fillna("").str.lower().str.contains(rech, na=False)
                df_a = df_a[masque]

            if df_a.empty:
                st.info("Aucun résultat pour cette recherche.")
            else:
                st.caption(f"**{len(df_a)} ligne(s) trouvée(s)**")

                if "edit_achat_id" not in st.session_state:
                    st.session_state.edit_achat_id = None

                for _, a in df_a.iterrows():
                    ligne_id = a["id"]
                    deverrouillee = st.session_state.edit_achat_id == ligne_id

                    num_bl = a.get("numero_bl") if pd.notna(a.get("numero_bl")) else "—"
                    num_bc = a.get("numero_bc") if pd.notna(a.get("numero_bc")) else "—"

                    if not deverrouillee:
                        col1, col2, col3, col4, col5, col6, col7, col8, col9 = st.columns([1.2, 0.9, 1, 1.3, 1.3, 1.1, 1.1, 0.8, 0.5])
                        col1.write(f"**{a['date']}**")
                        col2.write(a["Type"])
                        col3.write(a["Carburant"])
                        col4.write(f"BL : {num_bl}")
                        col5.write(f"BC : {num_bc}")
                        col6.write(f"{float(a.get('quantite') or 0):,.0f} L")
                        col7.write(f"{float(a.get('montant') or 0):,.0f} F")
                        doc = a.get("document_url")
                        if pd.notna(doc) and doc:
                            col8.markdown(f'<a href="{doc}" target="_blank">📄</a>', unsafe_allow_html=True)
                        else:
                            col8.write("—")
                        if col9.button("✏️", key=f"edit_a_{ligne_id}"):
                            st.session_state.edit_achat_id = ligne_id
                            st.rerun()
                        st.markdown("---")
                    else:
                        with st.form(f"form_edit_achat_{ligne_id}"):
                            st.markdown(f"**Modifier l'achat du {a['date']}**")
                            cc1, cc2, cc3 = st.columns(3)
                            new_date = cc1.date_input("Date", value=pd.to_datetime(a["date"]).date(), key=f"a_date_{ligne_id}")
                            new_qte = cc2.number_input("Quantité (L)", value=float(a.get("quantite") or 0), min_value=0.0, key=f"a_qte_{ligne_id}")
                            new_prix = cc3.number_input("Prix unitaire (F/L)", value=float(a.get("prix_unitaire") or 0), min_value=0.0, key=f"a_prix_{ligne_id}")

                            cc4, cc5 = st.columns(2)
                            new_bl = cc4.text_input("N° BL", value=str(a.get("numero_bl") or ""), key=f"a_bl_{ligne_id}")
                            new_bc = cc5.text_input("N° BC", value=str(a.get("numero_bc") or ""), key=f"a_bc_{ligne_id}")

                            cc6, cc7 = st.columns(2)
                            new_num_cheque = cc6.text_input("N° chèque", value=str(a.get("numero_cheque") or ""), key=f"a_chq_{ligne_id}")
                            new_doc = cc7.file_uploader("Nouvelle preuve (optionnel)", type=["pdf", "png", "jpg", "jpeg"], key=f"a_doc_{ligne_id}")

                            new_montant = new_qte * new_prix
                            st.caption(f"Montant recalculé : **{new_montant:,.0f} F**")

                            col_save, col_cancel, col_del = st.columns(3)
                            with col_save:
                                save = st.form_submit_button("💾 Enregistrer", use_container_width=True)
                            with col_cancel:
                                cancel = st.form_submit_button("❌ Annuler", use_container_width=True)
                            with col_del:
                                delete = st.form_submit_button("🗑️ Supprimer", use_container_width=True)

                            if save:
                                try:
                                    update_data = {
                                        "date": new_date.isoformat(),
                                        "quantite": new_qte,
                                        "prix_unitaire": new_prix,
                                        "montant": new_montant,
                                        "numero_bl": new_bl or None,
                                        "numero_bc": new_bc or None,
                                        "numero_cheque": new_num_cheque or None,
                                    }
                                    if new_doc is not None:
                                        if new_doc.type in ["image/jpeg", "image/png"]:
                                            file_bytes = compress_image(new_doc)
                                            ext = "jpg"
                                        else:
                                            file_bytes = new_doc.read()
                                            ext = new_doc.name.split(".")[-1]
                                        file_name = f"achats/{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}.{ext}"
                                        conn.storage.from_("justificatifs").upload(path=file_name, file=file_bytes)
                                        update_data["document_url"] = conn.storage.from_("justificatifs").get_public_url(file_name)

                                    conn.table("achats").update(update_data).eq("id", ligne_id).execute()
                                    log_audit(get_initiales(), "achats", ligne_id, "modification",
                                              {k: a.get(k) for k in update_data}, update_data)
                                    st.session_state.edit_achat_id = None
                                    st.success("Achat modifié ✅")
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"Erreur : {e}")

                            if cancel:
                                st.session_state.edit_achat_id = None
                                st.rerun()

                            if delete:
                                conn.table("achats").delete().eq("id", ligne_id).execute()
                                st.session_state.edit_achat_id = None
                                st.success("Achat supprimé ✅")
                                st.rerun()
                        st.markdown("---")

                st.markdown("### Totaux sur la période")
                receptions = df_a[df_a["type_operation"] == "reception"] if not df_a.empty else pd.DataFrame()
                commandes = df_a[df_a["type_operation"] == "commande"] if not df_a.empty else pd.DataFrame()

                c1, c2, c3 = st.columns(3)
                c1.metric("Litres reçus", f"{receptions['quantite'].sum() if not receptions.empty else 0:,.0f} L")
                c2.metric("Litres commandés", f"{commandes['quantite_commandee'].fillna(0).sum() if not commandes.empty else 0:,.0f} L")
                c3.metric("Montant achats", f"{receptions['montant'].sum() if not receptions.empty else 0:,.0f} F")

# ============================================================
# Onglet 6 — Historique et correction
# ============================================================
def onglet_historique():
    st.subheader("📜 Historique et correction")

    col1, col2 = st.columns(2)
    with col1:
        debut = st.date_input("Du", value=date.today() - timedelta(days=30), key="hist_debut")
    with col2:
        fin = st.date_input("Au", value=date.today(), key="hist_fin")

    tab_saisies, tab_achats, tab_bilans = st.tabs([
        "✍️ Saisies du jour", "📦 Réceptions / Commandes", "📑 Bilans Validés"
    ])

    with tab_saisies:
        res = conn.table("mouvements_journaliers").select("*").gte("date", debut.isoformat()).lte("date", fin.isoformat()).order("date", desc=True).execute()
        if res.data:
            df = pd.DataFrame(res.data)
            carburants = {c["id"]: c["nom"] for c in get_carburants()}
            df["carburant"] = df["carburant_id"].map(carburants)
            if "lignes_deverrouillees" not in st.session_state:
                st.session_state.lignes_deverrouillees = set()

            for _, m in df.iterrows():
                ligne_id = m["id"]
                deverrouillee = ligne_id in st.session_state.lignes_deverrouillees
                c1, c2, c3, c4, c5, c6 = st.columns([1.5, 1.5, 1.2, 1.2, 1.5, 0.6])
                c1.write(f"**{m['date']}**")
                c2.write(f"{m['carburant']}")
                c3.write(f"{m['ventes']:.0f} L")
                c4.write(f"{m['recette']:,.0f} F")
                c5.write(f"Par: {m.get('saisi_par', '?')}")
                with c6:
                    if st.button("🔓" if deverrouillee else "🔒", key=f"c_{ligne_id}"):
                        if deverrouillee:
                            st.session_state.lignes_deverrouillees.discard(ligne_id)
                        else:
                            st.session_state.lignes_deverrouillees.add(ligne_id)
                        st.rerun()

                if deverrouillee:
                    with st.form(f"f_{ligne_id}"):
                        cc1, cc2, cc3 = st.columns(3)
                        new_sd = cc1.number_input("Stock début", value=float(m["stock_debut"]), key=f"sd_{ligne_id}")
                        new_en = cc1.number_input("Entrées", value=float(m["entrees"]), key=f"en_{ligne_id}")
                        new_ve = cc2.number_input("Ventes", value=float(m["ventes"]), key=f"ve_{ligne_id}")
                        new_pr = cc2.number_input("Prix", value=float(m["prix_vente"]), key=f"pr_{ligne_id}")
                        new_ja = cc3.number_input("Jauge", value=float(m["jauge_reelle"]) if m.get("jauge_reelle") else 0.0, key=f"ja_{ligne_id}")

                        save = st.form_submit_button("💾 Sauvegarder")
                        if save:
                            n_sf = new_sd + new_en - new_ve
                            n_rec = new_ve * new_pr
                            nouvelle = {"stock_debut": new_sd, "entrees": new_en, "ventes": new_ve,
                                        "stock_fin": n_sf, "prix_vente": new_pr, "recette": n_rec,
                                        "jauge_reelle": new_ja if new_ja > 0 else None}
                            conn.table("mouvements_journaliers").update(nouvelle).eq("id", ligne_id).execute()
                            log_audit(get_initiales(), "mouvements_journaliers", ligne_id, "modification",
                                      {k: m.get(k) for k in nouvelle}, nouvelle)
                            st.session_state.lignes_deverrouillees.discard(ligne_id)
                            st.rerun()
                st.markdown("---")

    with tab_achats:
        res_a = conn.table("achats").select("*").gte("date", debut.isoformat()).lte("date", fin.isoformat()).order("date", desc=True).execute()
        if res_a.data:
            df_a = pd.DataFrame(res_a.data)
            df_a["Type"] = df_a["type_operation"].map({"reception": "Réception", "commande": "Commande"})
            df_a["Justificatif"] = df_a["document_url"].apply(lambda u: f'<a href="{u}" target="_blank">📄 Voir</a>' if u else "—")
            st.write(df_a[["date", "Type", "numero_bl", "numero_bc", "quantite", "montant", "saisi_par", "Justificatif"]].to_html(escape=False, index=False), unsafe_allow_html=True)
        else:
            st.info("Aucun achat sur cette période.")

    with tab_bilans:
        res_b = conn.table("bilans_mensuels").select("*").order("date_generation", desc=True).execute()
        if res_b.data:
            for b in res_b.data:
                with st.expander(f"Bilan du {b['mois']} (généré le {b['date_generation'][:10]}) - Par {b.get('saisi_par', '?')}"):
                    c1, c2, c3 = st.columns(3)
                    c1.metric("Recettes", f"{b['total_recettes']:,.0f} F")
                    c2.metric("Dépenses", f"{b['total_charges_fixes'] + b['total_charges_variables'] + b['total_salaires'] + b['total_remboursements']:,.0f} F")
                    c3.metric("Bénéfice / Perte", f"{b['benefice_net']:,.0f} F")
                    st.json(b["details_json"])
        else:
            st.info("Aucun bilan validé pour l'instant.")


# ============================================================
# Fonction principale
# ============================================================
def afficher():
    st.header("📝 Espace Comptable")

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "✍️ Saisie du jour",
        "📅 Totaux mensuels",
        "💰 Charges",
        "📦 Réceptions / Commandes",
        "⚖️ Bilan",
        "📜 Historique et correction",
    ])
    with tab1:
        onglet_saisie_jour()
    with tab2:
        onglet_totaux_mensuels()
    with tab3:
        onglet_charges()
    with tab4:
        onglet_receptions_commandes()
    with tab5:
        onglet_bilan()
    with tab6:
        onglet_historique()