import streamlit as st
from auth import verify_user
import scheduler  # dispara materializaciones "lazy"
from crear_admin import ensure_admin_user
from PIL import Image

from remember import (
    ensure_tables,
    validate_token,
    issue_token,
    revoke_token,
    current_token_in_url,
    set_url_token,
    clear_url_token,
)

from pathlib import Path
import base64
import extra_streamlit_components as stx  # para cookies
from accesos_qr import (
    QR_PARAM, QR_SESSION, autenticar_tarjeta, destino_qr, ensure_table as ensure_qr_table,
    jugador_de_tarjeta,
)

# === NUEVO: nombre y logo de la app ===
ICON_PATH = Path(__file__).with_name("assets").joinpath("topologobaja.png")

st.set_page_config(
    page_title="TopoPartidos",              # nombre que va a tomar el atajo
    page_icon=str(ICON_PATH),               # tu logo
    layout="centered",                      # opcional, solo estética
)


# ---------------------------
# CookieManager para remember-me
# ---------------------------
COOKIE_NAME = "auth_token"
cookie_manager = stx.CookieManager(key="topo_auth_cookie")  # una sola instancia por run

# ---------------------------
# FIX: Rerun diferido
# - Evita que st.rerun() ocurra antes de que CookieManager persista "auth_token"
# ---------------------------
if st.session_state.pop("_deferred_rerun", False):
    st.rerun()


def get_token_from_cookie() -> str:
    try:
        cookies = cookie_manager.get_all() or {}
        return cookies.get(COOKIE_NAME, "") or ""
    except Exception:
        return ""


def set_token_cookie(token: str):
    try:
        cookie_manager.set(COOKIE_NAME, token)
    except Exception:
        pass


def clear_token_cookie():
    try:
        cookie_manager.delete(COOKIE_NAME)
    except Exception:
        pass


# ---------------------------
# UI: logo para pantalla de login
# ---------------------------
def _hero_logo_login(width_px: int = 200, opacity: float = 0.95):
    logo_path = Path(__file__).with_name("assets").joinpath("topo_logo_blanco.png")
    if logo_path.exists():
        b64 = base64.b64encode(logo_path.read_bytes()).decode("ascii")
        st.markdown(
            f"""
            <div style="display:flex;justify-content:center;margin:8px 0 18px 0;">
              <img src="data:image/png;base64,{b64}" alt="Topo" style="width:{width_px}px;opacity:{opacity};"/>
            </div>
            """,
            unsafe_allow_html=True,
        )

# ==================================================
#  Autologin por token (URL o cookie)
# ==================================================
# Inicializar una sola vez por sesión; marcar sólo después de completar.
if not st.session_state.get("_startup_ready"):
    ensure_admin_user()
    ensure_tables()
    ensure_qr_table()
    st.session_state["_startup_ready"] = True

qr_recibido = QR_PARAM in st.query_params
if qr_recibido:
    codigos = st.query_params.get_all(QR_PARAM)
    del st.query_params[QR_PARAM]
    if "user" in st.session_state:
        st.info("Para entrar con otra tarjeta, cerrá sesión y volvé a escanearla.")
    else:
        sesion = autenticar_tarjeta(codigos[0], destino_qr(st.context.headers)) if len(codigos) == 1 else None
        if sesion:
            clear_url_token()
            st.session_state[QR_SESSION] = sesion
            st.session_state.jugador_page = "menu"
        else:
            st.warning("El QR no está vigente. Podés ingresar con tu usuario y contraseña.")

if QR_SESSION in st.session_state:
    jugador_qr = jugador_de_tarjeta(st.session_state[QR_SESSION], destino_qr(st.context.headers))
    if jugador_qr:
        st.session_state.user = jugador_qr
    else:
        for key in (QR_SESSION, "user", "jugador_page", "flash"):
            st.session_state.pop(key, None)
        st.info("Terminó el acceso por tarjeta. Volvé a escanearla si sigue vigente.")

if "user" not in st.session_state and not qr_recibido:
    url_token = current_token_in_url()

    if url_token:
        # Caso normal: token en la URL (?auth=...)
        user_from_token = validate_token(url_token)
        if user_from_token:
            st.session_state.user = user_from_token
            st.rerun()
    else:
        # Si la URL no tiene token, probamos leerlo de cookie
        cookie_token = get_token_from_cookie()
        if cookie_token:
            user_from_token = validate_token(cookie_token)
            if user_from_token:
                # Reinyectamos el token a la URL para mantener el flujo actual
                set_url_token(cookie_token)
                st.session_state.user = user_from_token
                st.rerun()

# =============================
# CSS global: ocultar “cadenitas” (anchors de títulos)
# =============================
st.markdown(
    """
<style>
  :where(h1,h2,h3,h4,h5,h6) a[href^="#"] {
    display: none !important;
    visibility: hidden !important;
  }
</style>
""",
    unsafe_allow_html=True,
)

st.markdown(
    """
<style>
  /* oculta el botón de 'ver a pantalla completa' que Streamlit agrega a imágenes */
  button[title="View fullscreen"] { display: none !important; }
</style>
""",
    unsafe_allow_html=True,
)

# =============================
# Encabezado minimal + Logout (condicional)
# =============================
col_title, col_btn = st.columns([0.9, 0.1])

with col_title:
    # portada limpia, sin títulos
    pass

with col_btn:
    if "user" in st.session_state:
        user = st.session_state.get("user") or {}
        # Botón de menú ⋮ con Popover (si tu versión de Streamlit lo soporta)
        if hasattr(st, "popover"):
            with st.popover("⋮"):
                if st.button("Cerrar sesión", key="logout_from_menu"):
                    tok = current_token_in_url()
                    if tok:
                        revoke_token(tok)
                        clear_url_token()
                    clear_token_cookie()  # limpiamos la cookie

                    for k in list(st.session_state.keys()):
                        if k in ("user", "admin_page", "jugador_page", "flash", QR_SESSION, "tarjetas_qr_pdf"):
                            del st.session_state[k]
                    st.rerun()
                # Opcionales:
                if user.get("rol") == "jugador":
                    if st.button("Mi perfil", key="menu_perfil"):
                        st.session_state["jugador_page"] = "perfil"
                        st.rerun()
        else:
            # Fallback para versiones sin st.popover: un expander con el mismo contenido
            with st.expander("⋮", expanded=False):
                if st.button("Cerrar sesión", key="logout_from_menu_fallback"):
                    tok = current_token_in_url()
                    if tok:
                        revoke_token(tok)
                        clear_url_token()
                    clear_token_cookie()  # limpiamos la cookie

                    for k in list(st.session_state.keys()):
                        if k in ("user", "admin_page", "jugador_page", "flash", QR_SESSION, "tarjetas_qr_pdf"):
                            del st.session_state[k]
                    st.rerun()
                if user.get("rol") == "jugador":
                    if st.button("Mi perfil", key="menu_perfil_fallback"):
                        st.session_state["jugador_page"] = "perfil"
                        st.rerun()


# --- LOGIN ---
if "user" not in st.session_state:
    _hero_logo_login(width_px=180)

    username = st.text_input("Usuario")
    password = st.text_input("Contraseña", type="password")
    remember_me = st.checkbox("Mantener sesión en este dispositivo", value=True)

    if st.button("Ingresar"):
        user = verify_user(username, password)
        if user:
            try:
                if hasattr(user, "keys"):
                    user = {k: user[k] for k in user.keys()}
            except Exception:
                pass

            st.session_state.user = user

            if remember_me:
                user_id = user.get("id")
                if not user_id:
                    from db import get_connection
                    with get_connection() as conn:
                        cur = conn.cursor()
                        cur.execute(
                            "SELECT id FROM usuarios WHERE username = ?",
                            (user["username"],),
                        )
                        row = cur.fetchone()
                    user_id = row[0] if row else None
                if user_id:
                    tok = issue_token(user_id)
                    set_url_token(tok)      # URL
                    set_token_cookie(tok)   # COOKIE

            # FIX: no hacer rerun inmediato, lo diferimos para que la cookie se escriba
            st.session_state["_deferred_rerun"] = True
            st.stop()
        else:
            st.error("Usuario o contraseña incorrectos")

else:
    user = st.session_state.get("user") or {}
    rol = user.get("rol")
    if rol is None:
        rol = "admin" if str(user.get("is_admin")).lower() in ("1", "true", "t", "yes") else "jugador"
        user["rol"] = rol
        st.session_state.user = user

    # ==================================================
    # PANEL ADMIN
    # ==================================================
    if rol == "admin":
        # Disparo LAZY también para el admin: materializa programaciones vencidas
        try:
            scheduler.run_programaciones_vencidas()
        except Exception:
            # Silencioso: nunca bloquear el panel admin por esto
            pass
        st.header(f"Panel Administrador - {user['username']}")
        if "admin_page" not in st.session_state:
            st.session_state.admin_page = None

        if st.session_state.admin_page is None:
            st.subheader("Selecciona una opción:")
            if st.button("1️⃣ Gestión de jugadores"):
                st.session_state.admin_page = "jugadores"
                st.rerun()
            if st.button("2️⃣ Gestión de canchas"):
                st.session_state.admin_page = "canchas"
                st.rerun()
            if st.button("3️⃣ Gestión de partidos"):
                st.session_state.admin_page = "crear_partido"
                st.rerun()
            if st.button("4️⃣ Generar equipos"):
                st.session_state.admin_page = "generar_equipos"
                st.rerun()
            if st.button("5️⃣ Registrar resultado"):
                st.session_state.admin_page = "registrar_resultado"
                st.rerun()
            if st.button("6️⃣ Historial"):
                st.session_state.admin_page = "historial"
                st.rerun()
            if st.button("7️⃣ Administrar usuarios"):
                st.session_state.admin_page = "usuarios"
                st.rerun()
            if st.button("8️⃣ Temporadas (cambio y cierre) 🗓️", key="btn_admin_temporadas"):
                st.session_state.admin_page = "temporadas"
                st.rerun()
            if st.button("9️⃣ Estadísticas globales 📊", key="btn_admin_global_stats"):
                st.session_state.admin_page = "estadisticas_globales"
                st.rerun()
            if st.button("Tarjetas con acceso QR"):
                st.session_state.admin_page = "tarjetas_qr"
                st.rerun()

        elif st.session_state.admin_page == "jugadores":
            import jugadores
            jugadores.panel_gestion()
        elif st.session_state.admin_page == "canchas":
            import canchas
            canchas.panel_canchas()
        elif st.session_state.admin_page == "crear_partido":
            import partidos
            partidos.panel_creacion()
        elif st.session_state.admin_page == "generar_equipos":
            import equipos
            equipos.panel_generacion()
        elif st.session_state.admin_page == "registrar_resultado":
            import cargaresultados
            cargaresultados.panel_resultados()
        elif st.session_state.admin_page == "historial":
            import historial
            historial.panel_historial()
        elif st.session_state.admin_page == "usuarios":
            import usuarios
            usuarios.panel_gestion()
        elif st.session_state.admin_page == "temporadas":
            import admin_temporadas
            admin_temporadas.panel_temporadas()
        elif st.session_state.admin_page == "estadisticas_globales":
            import admin_stats
            admin_stats.panel_estadisticas_globales()
        elif st.session_state.admin_page == "tarjetas_qr":
            import admin_tarjetas
            admin_tarjetas.panel()

    # ==================================================
    # PANEL JUGADOR
    # ==================================================
    elif rol == "jugador":
        import jugador_panel

        if "jugador_page" not in st.session_state:
            st.session_state.jugador_page = "menu"

        if st.session_state.jugador_page == "menu":
            jugador_panel.panel_menu_jugador(user)
        elif st.session_state.jugador_page == "partidos":
            jugador_panel.panel_partidos_disponibles(user)
        elif st.session_state.jugador_page == "stats":
            jugador_panel.panel_mis_estadisticas(user)
        elif st.session_state.jugador_page == "perfil":
            if QR_SESSION in st.session_state:
                st.info("Para editar tu perfil, ingresá con tu usuario y contraseña.")
                if st.button("Volver al menú"):
                    st.session_state.jugador_page = "menu"
                    st.rerun()
            else:
                jugador_panel.panel_mi_perfil(user)
        elif st.session_state.jugador_page == "info_topo":
            jugador_panel.panel_info_topo(user)
        else:
            st.session_state.jugador_page = "menu"
            st.rerun()
