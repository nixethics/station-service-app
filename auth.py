import streamlit as st
import bcrypt
from utils import conn
from cookies_helper import (
    get_user_email_from_anywhere,
    save_user_email,
    clear_user_email,
)


def verifier_identifiants(email: str, mot_de_passe: str):
    result = (conn.table("utilisateurs")
              .select("*")
              .eq("email", email.strip().lower())
              .eq("actif", True)
              .execute())

    if not result.data:
        return None

    utilisateur = result.data[0]
    hash_stocke_str = utilisateur.get("mot_de_passe_hash")

    if not hash_stocke_str:
        return None

    try:
        if bcrypt.checkpw(mot_de_passe.encode("utf-8"), hash_stocke_str.encode("utf-8")):
            return utilisateur
    except Exception:
        return None

    return None


def ecran_connexion():
    """Affiche le formulaire de connexion. Retourne l'utilisateur si connecté."""
    # Si déjà connecté dans la session
    if "utilisateur" in st.session_state and st.session_state.utilisateur:
        return st.session_state.utilisateur

    # --- RESTAURATION AUTOMATIQUE ---
    saved_email = get_user_email_from_anywhere()
    if saved_email:
        res = (conn.table("utilisateurs")
               .select("*")
               .eq("email", saved_email)
               .eq("actif", True)
               .execute())
        if res.data:
            st.session_state.utilisateur = res.data[0]
            return st.session_state.utilisateur

    # --- FORMULAIRE DE CONNEXION ---
    st.markdown(
        """
        <div style='text-align: center; padding: 40px 0 20px 0;'>
            <h1>⛽ Station-Service</h1>
            <p style='color: #888;'>Connectez-vous pour accéder à l'application</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns([1, 1, 1])
    with col2:
        with st.form("form_connexion"):
            email = st.text_input("Email", placeholder="nom@station.com")
            mot_de_passe = st.text_input("Mot de passe", type="password")
            submit = st.form_submit_button("Se connecter", use_container_width=True)

            if submit:
                if not email or not mot_de_passe:
                    st.error("Veuillez remplir tous les champs.")
                else:
                    utilisateur = verifier_identifiants(email, mot_de_passe)
                    if utilisateur:
                        st.session_state.utilisateur = utilisateur
                        save_user_email(utilisateur["email"])
                        st.rerun()
                    else:
                        st.error("❌ Email ou mot de passe incorrect.")

    return None


def deconnexion():
    if "utilisateur" in st.session_state:
        del st.session_state.utilisateur
    clear_user_email()
    st.rerun()


def utilisateur_actuel():
    return st.session_state.get("utilisateur")


def role_actuel():
    u = utilisateur_actuel()
    return u["role"] if u else None