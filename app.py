import streamlit as st

st.set_page_config(page_title="Station-Service", layout="wide")

import auth

# === Écran de connexion ===
utilisateur = auth.ecran_connexion()

if not utilisateur:
    st.stop()

# === Infos utilisateur ===
role = utilisateur["role"]
nom = utilisateur["nom"]
st.sidebar.title("⛽ Station-Service")
st.sidebar.markdown(f"**{nom}**")
st.sidebar.caption(f"Rôle : {role}")

# === Affichage des prix actuels ===
st.sidebar.markdown("---")
st.sidebar.markdown("**💵 Prix actuels**")
from utils import get_carburants, get_prix_au
from datetime import date as _date
for c in get_carburants():
    prix = get_prix_au(c["id"], _date.today())
    st.sidebar.markdown(f"**{c['nom']}** : {prix:,.0f} F/L")

st.sidebar.markdown("---")
# === Vues accessibles selon le rôle ===
VUES_AUTORISEES = {
    "admin":      ["💵 Prix carburants", "📝 Comptable", "📊 Gérant",
                   "⛽ Pompiste", "📨 Secrétaire", "⚙️ Admin"],
    "gerant":     ["💵 Prix carburants", "📊 Gérant"],
    "comptable":  ["💵 Prix carburants", "📝 Comptable", "📊 Gérant"],
    "pompiste":   ["⛽ Pompiste", "📨 Secrétaire"],
    "secretaire": ["📨 Secrétaire"],
}

vues = VUES_AUTORISEES.get(role, [])

if not vues:
    st.error("Aucune vue accessible pour votre rôle. Contactez l'administrateur.")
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

if page == "💵 Prix carburants":
    vue_prix.afficher()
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