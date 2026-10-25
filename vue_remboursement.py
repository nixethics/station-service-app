import streamlit as st
from PIL import Image
import io
from datetime import date, datetime
import uuid
import pandas as pd
from utils import conn, log_audit


def compress_image(file, max_size=(1200, 1200), quality=75):
    try:
        img = Image.open(file)
        img.thumbnail(max_size, Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        img.convert('RGB').save(buffer, format='JPEG', quality=quality)
        return buffer.getvalue()
    except Exception:
        return file.read()


def afficher():
    st.header("🏦 Gestion des Remboursements et Crédits")

    tab_suivi, tab_nouveau, tab_archives, tab_bilan = st.tabs([
        "💳 Suivi des Crédits",
        "➕ Ajouter un Crédit",
        "📁 Archives",
        "📊 Bilan",
    ])

    nom_user = st.session_state.get("utilisateur", {}).get("nom", "Inconnu")

    # ==========================================
    # SOUS-ONGLET 1 : SUIVI
    # ==========================================
    with tab_suivi:
        res = conn.table("credits").select("*").eq("archive", False).order("nom_entite").execute()
        if not res.data:
            st.info("Aucun crédit actif. Utilisez l'onglet '➕ Ajouter un Crédit'.")
        else:
            for c in res.data:
                initial = float(c["montant_initial"])
                rembourse = float(c["montant_rembourse"])
                reste = initial - rembourse
                mensualite = float(c["mensualite"]) if c.get("mensualite") else 0.0
                date_echeance = c.get("date_echeance")
                type_credit = c.get("type_credit", "mensualite_fixe")

                # Calcul de la prévision uniquement si mensualité renseignée
                if type_credit == "mensualite_fixe" and mensualite > 0:
                    mois_restants = int(reste / mensualite)
                    if reste % mensualite > 0:
                        mois_restants += 1
                    texte_prevision = f"**{mois_restants} mois**"
                else:
                    texte_prevision = "— (libre)"

                pourcentage = (rembourse / initial) * 100 if initial > 0 else 0

                # Icône selon le type
                icone_type = {
                    "mensualite_fixe": "📅",
                    "libre": "🔄",
                    "ponctuel": "💥"
                }.get(type_credit, "💳")

                with st.container(border=True):
                    col_titre, col_btn = st.columns([4, 1])
                    with col_titre:
                        st.subheader(f"{icone_type} Crédit : {c['nom_entite']}")
                    with col_btn:
                        if st.button("📁 Fin & Archiver", key=f"btn_arch_{c['id']}", use_container_width=True):
                            st.session_state.archive_id = c["id"]
                            st.rerun()

                    if st.session_state.get("archive_id") == c["id"]:
                        with st.container(border=True):
                            st.warning(f"⚠️ Vous êtes sur le point d'archiver le crédit **{c['nom_entite']}**.")
                            if reste > 0:
                                st.error(f"❌ Ce crédit n'est **PAS totalement remboursé**. Reste : **{reste:,.0f} F**")
                            else:
                                st.success("✅ Ce crédit est totalement remboursé.")
                            motif = st.text_area("Motif d'archivage (obligatoire)", key=f"motif_{c['id']}")
                            col_ok, col_no = st.columns(2)
                            with col_ok:
                                if st.button("✅ Confirmer", type="primary", use_container_width=True,
                                             key=f"ok_arch_{c['id']}", disabled=(not motif or len(motif.strip()) < 3)):
                                    conn.table("credits").update({
                                        "archive": True, "motif_archive": motif.strip(),
                                        "date_archive": datetime.now().isoformat(),
                                    }).eq("id", c["id"]).execute()
                                    log_audit(nom_user, "credits", c["id"], "modification",
                                              {"archive": False}, {"archive": True, "motif": motif})
                                    st.session_state.archive_id = None
                                    st.success("Crédit archivé ✅")
                                    st.rerun()
                            with col_no:
                                if st.button("❌ Annuler", use_container_width=True, key=f"no_arch_{c['id']}"):
                                    st.session_state.archive_id = None
                                    st.rerun()

                    st.markdown(f"""
                    <div style="display: flex; justify-content: space-between; margin-bottom: 10px;">
                        <div style="background-color: #ff4b4b; color: white; padding: 10px; border-radius: 5px; text-align: center; width: 30%;">
                            <b>Dette Initiale</b><br>{initial:,.0f} F
                        </div>
                        <div style="background-color: #ffa500; color: white; padding: 10px; border-radius: 5px; text-align: center; width: 30%;">
                            <b>Reste à Payer</b><br>{reste:,.0f} F
                        </div>
                        <div style="background-color: #00cc66; color: white; padding: 10px; border-radius: 5px; text-align: center; width: 30%;">
                            <b>Déjà Remboursé</b><br>{rembourse:,.0f} F
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

                    st.progress(min(pourcentage / 100, 1.0), text=f"Progression : {pourcentage:.1f} %")

                    col1, col2, col3 = st.columns(3)
                    if type_credit == "mensualite_fixe" and mensualite > 0:
                        col1.info(f"💵 Mensualité : **{mensualite:,.0f} F/mois**")
                    else:
                        col1.caption("💵 Pas de mensualité fixe")
                    col2.warning(f"⏳ Prévision : {texte_prevision}")
                    if date_echeance:
                        try:
                            ech = pd.to_datetime(date_echeance).date()
                            jours_restants = (ech - date.today()).days
                            if jours_restants < 0:
                                col3.error(f"⚠️ Échéance dépassée\n{ech.strftime('%d/%m/%Y')}")
                            elif jours_restants < 30:
                                col3.warning(f"⏰ Échéance proche\n{ech.strftime('%d/%m/%Y')}")
                            else:
                                col3.success(f"📅 Échéance : {ech.strftime('%d/%m/%Y')}")
                        except Exception:
                            col3.write(f"📅 Échéance : {date_echeance}")
                    else:
                        col3.caption("Pas d'échéance définie")

                    with st.form(f"form_remb_{c['id']}"):
                        st.markdown("**Ajouter un versement** (avec preuve)")
                        col_d, col_m = st.columns(2)
                        with col_d:
                            date_v = st.date_input("Date du dépôt", value=date.today(), key=f"date_v_{c['id']}")
                        with col_m:
                            valeur_defaut = mensualite if mensualite > 0 else 0.0
                            montant_ajout = st.number_input("Montant versé (F)", min_value=0.0, step=1000.0,
                                                            value=valeur_defaut, key=f"mnt_{c['id']}")
                        preuve = st.file_uploader("📸 Preuve de paiement (photo ou PDF)",
                                                  type=["pdf", "png", "jpg", "jpeg"], key=f"preuve_{c['id']}")
                        submit = st.form_submit_button("💾 Enregistrer le versement", use_container_width=True)

                        if submit and montant_ajout > 0:
                            try:
                                document_url = None
                                if preuve is not None:
                                    if preuve.type in ["image/jpeg", "image/png"]:
                                        file_bytes = compress_image(preuve)
                                        ext = "jpg"
                                    else:
                                        file_bytes = preuve.read()
                                        ext = preuve.name.split(".")[-1]
                                    file_name = f"banque/{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}.{ext}"
                                    conn.storage.from_("justificatifs").upload(path=file_name, file=file_bytes)
                                    document_url = conn.storage.from_("justificatifs").get_public_url(file_name)

                                conn.table("remboursements_banque").insert({
                                    "date": date_v.isoformat(), "nom_entite": c["nom_entite"],
                                    "montant": montant_ajout, "document_url": document_url, "saisi_par": nom_user,
                                }).execute()

                                nouveau_rembourse = min(rembourse + montant_ajout, initial)
                                conn.table("credits").update({"montant_rembourse": nouveau_rembourse}).eq("id", c["id"]).execute()
                                log_audit(nom_user, "credits", c["id"], "modification",
                                          {"montant_rembourse": rembourse},
                                          {"montant_rembourse": nouveau_rembourse, "versement": montant_ajout})
                                st.success(f"Versement de {montant_ajout:,.0f} F enregistré ✅")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Erreur : {e}")

                    res_v = conn.table("remboursements_banque").select("*").eq("nom_entite", c["nom_entite"]).order("date", desc=True).execute()
                    if res_v.data:
                        with st.expander(f"📋 Historique des versements ({len(res_v.data)})"):
                            df_v = pd.DataFrame(res_v.data)
                            df_v["Justificatif"] = df_v["document_url"].apply(
                                lambda u: f'<a href="{u}" target="_blank">📄 Voir</a>' if u else "—")
                            st.write(
                                df_v[["date", "montant", "saisi_par", "Justificatif"]]
                                .rename(columns={"date": "Date", "montant": "Montant (F)", "saisi_par": "Saisi par"})
                                .to_html(escape=False, index=False),
                                unsafe_allow_html=True
                            )

    # ==========================================
    # SOUS-ONGLET 2 : AJOUTER UN CRÉDIT
    # ==========================================
    with tab_nouveau:
        st.markdown("### ➕ Ajouter un ou plusieurs crédits")
        st.caption("Choisissez le type de crédit : avec mensualité fixe, libre, ou ponctuel.")

        if "nouveaux_credits" not in st.session_state:
            st.session_state.nouveaux_credits = []

        types_possibles = {
            "mensualite_fixe": "📅 Mensualité fixe (échéancier)",
            "libre": "🔄 Libre (versements variables)",
            "ponctuel": "💥 Ponctuel (remboursement unique)",
        }

        for i, ligne in enumerate(st.session_state.nouveaux_credits):
            with st.container(border=True):
                uid = ligne["uid"]
                c1, c2, c3, c4, c5 = st.columns([2, 1.5, 1.5, 1.5, 0.5])
                ligne["nom_entite"] = c1.text_input("Nom du crédit *", value=ligne.get("nom_entite", ""), key=f"nc_nom_{uid}")
                ligne["montant_initial"] = c2.number_input("Montant initial (F) *", min_value=0.0, step=100000.0,
                                                          value=ligne.get("montant_initial", 0.0), key=f"nc_init_{uid}")
                ligne["montant_rembourse"] = c3.number_input("Déjà remboursé (F)", min_value=0.0, step=10000.0,
                                                            value=ligne.get("montant_rembourse", 0.0), key=f"nc_remb_{uid}")

                # Choix du type
                type_actuel = ligne.get("type_credit", "mensualite_fixe")
                type_options = list(types_possibles.keys())
                index_type = type_options.index(type_actuel) if type_actuel in type_options else 0
                ligne["type_credit"] = c4.selectbox(
                    "Type de crédit",
                    type_options,
                    index=index_type,
                    format_func=lambda x: types_possibles[x],
                    key=f"nc_type_{uid}"
                )

                if c5.button("🗑️", key=f"nc_del_{uid}"):
                    st.session_state.nouveaux_credits = [l for l in st.session_state.nouveaux_credits if l["uid"] != uid]
                    st.rerun()

                # Mensualité : obligatoire uniquement pour mensualite_fixe
                col_mens, col_ech = st.columns([2, 3])
                with col_mens:
                    if ligne["type_credit"] == "mensualite_fixe":
                        ligne["mensualite"] = st.number_input(
                            "Mensualité (F) *", min_value=0.0, step=1000.0,
                            value=ligne.get("mensualite", 0.0), key=f"nc_mens_{uid}"
                        )
                    else:
                        ligne["mensualite"] = 0.0
                        st.caption("💵 Pas de mensualité pour ce type")

                with col_ech:
                    ligne["date_echeance"] = st.date_input("📅 Échéance (optionnel)",
                                                            value=ligne.get("date_echeance"),
                                                            key=f"nc_ech_{uid}")

        st.markdown("---")
        col_add, col_save = st.columns(2)

        with col_add:
            if st.button("➕ Ajouter une ligne", use_container_width=True, key="nc_add"):
                st.session_state.nouveaux_credits.append({
                    "uid": str(uuid.uuid4())[:8],
                    "nom_entite": "", "montant_initial": 0.0,
                    "montant_rembourse": 0.0, "mensualite": 0.0,
                    "date_echeance": None, "type_credit": "mensualite_fixe",
                })
                st.rerun()

        with col_save:
            if st.button("💾 Enregistrer tous les crédits", type="primary",
                         use_container_width=True, key="nc_save",
                         disabled=len(st.session_state.nouveaux_credits) == 0):
                succes = 0
                messages = []

                for l in st.session_state.nouveaux_credits:
                    nom = l.get("nom_entite", "").strip()
                    type_c = l.get("type_credit", "mensualite_fixe")

                    if not nom:
                        messages.append("⚠️ Une ligne n'a pas de nom, ignorée.")
                        continue
                    if l["montant_initial"] <= 0:
                        messages.append(f"⚠️ '{nom}' : montant initial doit être > 0, ignorée.")
                        continue
                    if type_c == "mensualite_fixe" and l["mensualite"] <= 0:
                        messages.append(f"⚠️ '{nom}' : mensualité obligatoire pour ce type, ignorée.")
                        continue

                    try:
                        existant = conn.table("credits").select("id").eq("nom_entite", nom).execute()
                        if existant.data:
                            messages.append(f"⚠️ '{nom}' existe déjà dans la base, ignorée.")
                            continue

                        data = {
                            "nom_entite": nom,
                            "montant_initial": l["montant_initial"],
                            "montant_rembourse": l["montant_rembourse"],
                            "mensualite": l["mensualite"],
                            "type_credit": type_c,
                            "saisi_par": nom_user,
                        }
                        if l.get("date_echeance"):
                            data["date_echeance"] = l["date_echeance"].isoformat()

                        conn.table("credits").insert(data).execute()
                        succes += 1
                    except Exception as e:
                        messages.append(f"❌ Erreur sur '{nom}' : {e}")

                if succes > 0:
                    st.success(f"{succes} crédit(s) ajouté(s) ✅")
                    st.session_state.nouveaux_credits = []
                    st.rerun()

                for m in messages:
                    st.warning(m)

    # ==========================================
    # SOUS-ONGLET 3 : ARCHIVES
    # ==========================================
    with tab_archives:
        st.markdown("### 📁 Crédits archivés")
        res_a = conn.table("credits").select("*").eq("archive", True).order("date_archive", desc=True).execute()

        if not res_a.data:
            st.info("Aucun crédit archivé pour l'instant.")
        else:
            for c in res_a.data:
                initial = float(c["montant_initial"])
                rembourse = float(c["montant_rembourse"])
                reste = initial - rembourse
                pourcentage = (rembourse / initial) * 100 if initial > 0 else 0

                if reste <= 0:
                    statut = "🟢"
                    texte_statut = "Totalement remboursé"
                elif rembourse > 0:
                    statut = "🟡"
                    texte_statut = f"Partiellement remboursé ({pourcentage:.0f}%)"
                else:
                    statut = "🔴"
                    texte_statut = "Non remboursé"

                with st.container(border=True):
                    col1, col2 = st.columns([3, 1])
                    with col1:
                        st.subheader(f"{statut} {c['nom_entite']}")
                        st.caption(f"Statut : **{texte_statut}**")
                    with col2:
                        st.metric("Reste dû", f"{max(reste, 0):,.0f} F")

                    col1, col2, col3 = st.columns(3)
                    col1.write(f"**Montant initial** : {initial:,.0f} F")
                    col2.write(f"**Déjà remboursé** : {rembourse:,.0f} F")
                    col3.write(f"**Archivé le** : {str(c.get('date_archive', ''))[:10]}")

                    st.markdown(f"**Motif d'archivage** : _{c.get('motif_archive', 'Non renseigné')}_")
                    st.progress(min(pourcentage / 100, 1.0), text=f"Progression : {pourcentage:.1f}%")

                    if st.button("↩️ Désarchiver ce crédit", key=f"btn_desarch_{c['id']}"):
                        conn.table("credits").update({
                            "archive": False, "motif_archive": None, "date_archive": None,
                        }).eq("id", c["id"]).execute()
                        st.success("Crédit désarchivé ✅")
                        st.rerun()

    # ==========================================
    # SOUS-ONGLET 4 : BILAN
    # ==========================================
    with tab_bilan:
        st.markdown("### 📊 Bilan des crédits et versements")

        res_all = conn.table("credits").select("*").execute()
        if not res_all.data:
            st.info("Aucun crédit.")
        else:
            credits_all = res_all.data
            total_emprunte = sum(float(c["montant_initial"]) for c in credits_all)
            total_rembourse = sum(float(c["montant_rembourse"]) for c in credits_all)
            total_restant = total_emprunte - total_rembourse

            c1, c2, c3 = st.columns(3)
            c1.metric("Total emprunté", f"{total_emprunte:,.0f} F")
            c2.metric("Total remboursé", f"{total_rembourse:,.0f} F")
            c3.metric("Reste à payer", f"{total_restant:,.0f} F")

            st.markdown("---")
            st.markdown("#### Détail par crédit")
            lignes = []
            for c in credits_all:
                ini = float(c["montant_initial"])
                rem = float(c["montant_rembourse"])
                reste = ini - rem
                pct = (rem / ini * 100) if ini > 0 else 0
                statut = "🟢" if reste <= 0 else ("🟡" if rem > 0 else "🔴")
                type_c = c.get("type_credit", "mensualite_fixe")
                icone = {"mensualite_fixe": "📅", "libre": "🔄", "ponctuel": "💥"}.get(type_c, "💳")
                lignes.append({
                    "Crédit": f"{icone} {c['nom_entite']}", "Statut": statut,
                    "Initial (F)": ini, "Remboursé (F)": rem,
                    "Reste (F)": reste, "% Remboursé": f"{pct:.1f}%",
                })
            st.dataframe(pd.DataFrame(lignes), use_container_width=True, hide_index=True)

            st.markdown("---")
            st.markdown("#### 📋 Historique de tous les versements")
            res_bq = conn.table("remboursements_banque").select("*").order("date", desc=True).execute()
            if res_bq.data:
                df = pd.DataFrame(res_bq.data)
                df["Justificatif"] = df["document_url"].apply(
                    lambda u: f'<a href="{u}" target="_blank">📄 Voir</a>' if u else "—")
                st.write(df[["date", "nom_entite", "montant", "saisi_par", "Justificatif"]]
                         .rename(columns={"date": "Date", "nom_entite": "Entité",
                                          "montant": "Montant (F)", "saisi_par": "Saisi par"})
                         .to_html(escape=False, index=False), unsafe_allow_html=True)
                st.markdown(f"**Total des versements : {df['montant'].sum():,.0f} F**")
            else:
                st.info("Aucun versement enregistré.")