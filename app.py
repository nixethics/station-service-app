import streamlit as st

st.set_page_config(page_title="Station-Service", layout="wide")

# Initialise le cookie manager AVANT tout
from cookies_helper import get_cookie_manager
get_cookie_manager()

import auth
from utils import get_carburants, get_prix_au
from datetime import date as _date

# === Écran de connexion (une seule fois) ===
utilisateur = auth.ecran_connexion()

if not utilisateur:
    st.stop()

# === À partir d'ici, l'utilisateur est connecté ===
role = utilisateur["role"]
nom = utilisateur["nom"]

st.sidebar.title("⛽ Station-Service")
st.sidebar.markdown(f"**{nom}**")
st.sidebar.caption(f"Rôle : {role}")

# === Affichage des prix actuels ===
st.sidebar.markdown("---")
st.sidebar.markdown("**💵 Prix actuels**")
for c in get_carburants():
    prix = get_prix_au(c["id"], _date.today())
    st.sidebar.markdown(f"**{c['nom']}** : {prix:,.0f} F/L")

st.sidebar.markdown("---")

# === Vues accessibles selon le rôle ===
VUES_AUTORISEES = {
    "admin":      ["💵 Prix carburants", "🏦 Remboursements", "👥 Employés",
                   "📝 Comptable", "📊 Gérant", "⛽ Pompiste", "📨 Secrétaire",
                   "⚙️ Admin"],
    "gerant":     ["💵 Prix carburants", "🏦 Remboursements", "👥 Employés","📝 Comptable",
                   "📊 Gérant"],
    "comptable":  ["💵 Prix carburants", "🏦 Remboursements", "👥 Employés",
                   "📝 Comptable", "📊 Gérant"],
    "pompiste":   ["⛽ Pompiste", "📨 Secrétaire"],
    "secretaire": ["📨 Secrétaire"],
}

vues = VUES_AUTORISEES.get(role, [])

if not vues:
    st.error("Aucune vue accessible pour votre rôle.")
    st.stop()

page = st.sidebar.radio("Navigation", vues)

st.sidebar.markdown("---")
if st.sidebar.button("🚪 Se déconnecter", use_container_width=True):
    auth.deconnexion()

# === Chargement des vues ===
import vue_comptable
import vue_gerant
import vue_pompiste
import vue_secretaire
import vue_admin
import vue_prix
import vue_remboursement
import vue_employes

if page == "💵 Prix carburants":
    vue_prix.afficher()
elif page == "🏦 Remboursements":
    vue_remboursement.afficher()
elif page == "👥 Employés":
    vue_employes.afficher()
elif page == "📝 Comptable":
    vue_comptable.afficher()
elif page == "📊 Gérant":
    vue_gerant.afficher()
elif page == "⛽ Pompiste":
    vue_pompiste.afficher()
elif page == "📨 Secrétaire":
    vue_secretaire.afficher()
elif page == "⚙️ Admin":
    vue_admin.afficher()