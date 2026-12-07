"""Emisión y revocación desde el panel administrador."""

from contextlib import closing
from datetime import datetime, timezone

import streamlit as st

from accesos_qr import destino_qr, emitir_tarjetas, revocar_tarjeta
from db import get_connection
from tarjetas_qr import generar_muestra, generar_plancha, leer_plancha


PDF_STATE = "tarjetas_qr_pdf"


def panel():
    st.subheader("Tarjetas con acceso QR")
    if st.button("Volver al menú"):
        st.session_state.pop(PDF_STATE, None)
        st.session_state.admin_page = None
        st.rerun()

    destino = destino_qr(st.context.headers)
    if not destino:
        st.error("No se pudo identificar el dominio autorizado de Topo Partidos.")
        return
    una_tarjeta = destino == "elo-futbol-dev.streamlit.app"

    with closing(get_connection()) as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, nombre FROM jugadores ORDER BY nombre, id")
        jugadores = cur.fetchall()
        cur.execute("""
            SELECT jugador_id FROM accesos_tarjeta
            WHERE revocado IS NULL AND vence > ? AND destino = ?
        """, (int(datetime.now(timezone.utc).timestamp()), destino))
        activos = {row[0] for row in cur.fetchall()}

    fuente = st.file_uploader("Plancha A3 personalizada del Wrapped 2026", type=["pdf"])
    if fuente:
        try:
            lector, tarjetas = leer_plancha(fuente.getvalue())
            if not una_tarjeta:
                una_tarjeta = st.radio("Cantidad a emitir", ("Una tarjeta", "Toda la plancha"),
                                       horizontal=True) == "Una tarjeta"
            if una_tarjeta:
                nombres_tarjeta = [t.nombre for t in tarjetas]
                default = nombres_tarjeta.index("FIDO") if "FIDO" in nombres_tarjeta else 0
                elegido = st.selectbox("Jugador para la prueba", nombres_tarjeta, index=default)
                tarjetas = [t for t in tarjetas if t.nombre == elegido]
            candidatos = {}
            for pid, nombre in ((r[0], r[1]) for r in jugadores):
                candidatos.setdefault(nombre.strip().casefold(), []).append(pid)
            ids = {}
            for tarjeta in tarjetas:
                matches = candidatos.get(tarjeta.nombre.casefold(), [])
                if len(matches) != 1:
                    raise ValueError(f"Revisá el nombre de {tarjeta.nombre}: hace falta una coincidencia única.")
                ids[tarjeta.nombre] = matches[0]
            if len(set(ids.values())) != len(ids):
                raise ValueError("Hay más de una tarjeta para el mismo jugador.")
        except (ValueError, OSError) as exc:
            st.error(str(exc))
        except Exception:
            st.error("No se pudo leer la plancha personalizada.")
        else:
            st.write(f"{len(ids)} tarjetas identificadas.")
            st.caption("El QR permite actuar como el jugador en la app. Guardá la plancha en privado y entregá cada tarjeta a su jugador.")
            reemplazar = False
            vigentes = activos.intersection(ids.values())
            if vigentes:
                reemplazar = st.checkbox(f"Anular los {len(vigentes)} QR vigentes de esta tanda y emitir otros")
            if st.button("Emitir y preparar para imprimir", disabled=bool(vigentes and not reemplazar)):
                def render(tokens):
                    if una_tarjeta:
                        return generar_muestra(lector, tarjetas[0], tokens[ids[elegido]], destino)
                    return generar_plancha(lector, tarjetas, {n: tokens[i] for n, i in ids.items()}, destino)

                try:
                    pdf, vence = emitir_tarjetas(
                        ids.values(), render, destino=destino,
                        reemplazar=reemplazar,
                    )
                except ValueError as exc:
                    st.error(str(exc))
                except Exception:
                    st.error("No se pudo generar la tanda completa. Revisá la conexión y la plancha.")
                else:
                    st.session_state[PDF_STATE] = (pdf, vence, set(ids.values()), una_tarjeta)
                    st.rerun()

    if PDF_STATE in st.session_state:
        pdf, vence, _, muestra = st.session_state[PDF_STATE]
        fecha = datetime.fromtimestamp(vence, timezone.utc).strftime("%d/%m/%Y")
        filename = "Futbol-126-Prueba-QR.pdf" if muestra else "Futbol-126-Tarjetas-QR-A3.pdf"
        st.download_button("Descargar PDF con QR", pdf, filename, mime="application/pdf")
        impresion = "Imprimí al 100 %." if muestra else "Imprimí al 100 % con giro por borde largo."
        st.caption(f"Vencimiento: {fecha} UTC. {impresion}")

    if activos:
        nombres = {r[0]: r[1] for r in jugadores if r[0] in activos}
        if nombres:
            pid = st.selectbox("Acceso vigente", list(nombres), format_func=nombres.__getitem__)
            if st.button("Revocar este QR"):
                revocar_tarjeta(pid, destino)
                if pid in st.session_state.get(PDF_STATE, (None, None, set()))[2]:
                    st.session_state.pop(PDF_STATE, None)
                st.rerun()
