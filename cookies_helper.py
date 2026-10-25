import streamlit as st
import extra_streamlit_components as stx

COOKIE_NAME = "station_user_email"
COOKIE_DURATION_DAYS = 30


def get_cookie_manager():
    """Retourne le CookieManager (une seule instance par session)."""
    if "cookie_manager_instance" not in st.session_state:
        st.session_state.cookie_manager_instance = stx.CookieManager(
            key="global_cookie_manager"
        )
    return st.session_state.cookie_manager_instance


def get_user_email_from_anywhere():
    """
    Cherche l'email de l'utilisateur dans cet ordre :
    1. Cookie (persistant après F5)
    2. Query params (backup, non filtré par Streamlit Cloud)
    Retourne l'email ou None.
    """
    # 1. Essayer le cookie
    try:
        cm = get_cookie_manager()
        if cm.ready():
            email = cm.get(COOKIE_NAME)
            if email:
                return email
    except Exception:
        pass

    # 2. Fallback : query params (URL)
    try:
        email = st.query_params.get("user")
        if email:
            return email
    except Exception:
        pass

    return None


def save_user_email(email):
    """Sauvegarde l'email dans le cookie ET dans les query params."""
    # Cookie
    try:
        cm = get_cookie_manager()
        cm.set(
            COOKIE_NAME,
            email,
            expires_at=None,  # Session cookie (ou définir une date)
            max_age=COOKIE_DURATION_DAYS * 24 * 60 * 60,  # 30 jours
            key="set_cookie_login",
        )
    except Exception:
        pass

    # Query params (backup)
    try:
        st.query_params["user"] = email
    except Exception:
        pass


def clear_user_email():
    """Supprime l'email du cookie et des query params."""
    try:
        cm = get_cookie_manager()
        cm.delete(COOKIE_NAME, key="del_cookie_logout")
    except Exception:
        pass

    try:
        if "user" in st.query_params:
            del st.query_params["user"]
    except Exception:
        pass