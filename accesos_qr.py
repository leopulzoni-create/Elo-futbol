"""Credenciales revocables de las tarjetas, separadas del login habitual."""

import hashlib
import re
import secrets
from contextlib import closing
from datetime import datetime, timezone

from db import get_connection


QR_PARAM = "qr"
QR_SESSION = "acceso_tarjeta"
SESSION_SECONDS = 12 * 60 * 60
QR_HOSTS = frozenset({"elo-futbol-dev.streamlit.app", "futbol126.streamlit.app"})
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)


def destino_qr(headers):
    host = (headers.get("Host") or "").lower().removesuffix(":443")
    return host if host in QR_HOSTS else None


def _hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _year_later(now):
    try:
        return now.replace(year=now.year + 1)
    except ValueError:  # 29 de febrero
        return now.replace(year=now.year + 1, day=28)


def ensure_table():
    with closing(get_connection()) as conn:
        conn.cursor().execute("""
            CREATE TABLE IF NOT EXISTS accesos_tarjeta (
                jugador_id INTEGER NOT NULL,
                destino TEXT NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                vence INTEGER NOT NULL,
                emitido INTEGER NOT NULL,
                revocado INTEGER,
                PRIMARY KEY (jugador_id, destino)
            )
        """)
        conn.commit()


def emitir_tarjetas(jugador_ids, generar_pdf, *, destino, reemplazar=False):
    """Renderiza primero. Si se puede guardar el lote completo, devuelve el PDF."""
    ids = tuple(jugador_ids)
    if destino not in QR_HOSTS or not ids or len(set(ids)) != len(ids):
        raise ValueError("La tanda debe tener jugadores distintos.")
    tokens = {pid: secrets.token_urlsafe(32) for pid in ids}
    pdf = generar_pdf(tokens)
    now = datetime.now(timezone.utc)
    emitido = int(now.timestamp())
    vence = int(_year_later(now).timestamp())
    with closing(get_connection()) as conn:
        cur = conn.cursor()
        try:
            for pid, token in tokens.items():
                hashed = _hash(token)
                cur.execute("""
                    INSERT INTO accesos_tarjeta (jugador_id, destino, token_hash, vence, emitido)
                    SELECT id, ?, ?, ?, ? FROM jugadores WHERE id = ?
                    ON CONFLICT(jugador_id, destino) DO UPDATE SET
                        token_hash = excluded.token_hash, vence = excluded.vence,
                        emitido = excluded.emitido, revocado = NULL
                    WHERE ? OR accesos_tarjeta.revocado IS NOT NULL OR accesos_tarjeta.vence <= ?
                """, (destino, hashed, vence, emitido, pid, reemplazar, emitido))
                cur.execute("SELECT token_hash FROM accesos_tarjeta WHERE jugador_id = ? AND destino = ?",
                            (pid, destino))
                row = cur.fetchone()
                if not row or row[0] != hashed:
                    raise ValueError("Hay un acceso vigente o un jugador inexistente. Revisá la tanda.")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return pdf, vence


def revocar_tarjeta(jugador_id, destino):
    with closing(get_connection()) as conn:
        conn.cursor().execute("""
            UPDATE accesos_tarjeta SET revocado = ?
            WHERE jugador_id = ? AND destino = ? AND revocado IS NULL
        """, (int(datetime.now(timezone.utc).timestamp()), jugador_id, destino))
        conn.commit()


def autenticar_tarjeta(token, destino):
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        return None
    now = int(datetime.now(timezone.utc).timestamp())
    session = (_hash(token), now + SESSION_SECONDS)
    return session if jugador_de_tarjeta(session, destino) else None


def jugador_de_tarjeta(session, destino):
    hashed, deadline = session
    now = int(datetime.now(timezone.utc).timestamp())
    if deadline <= now or destino not in QR_HOSTS:
        return None
    with closing(get_connection()) as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT j.id, j.nombre FROM accesos_tarjeta a
            JOIN jugadores j ON j.id = a.jugador_id
            WHERE a.token_hash = ? AND a.destino = ? AND a.revocado IS NULL AND a.vence > ?
        """, (hashed, destino, now))
        row = cur.fetchone()
    if row:
        return {"jugador_id": row[0], "username": row[1], "rol": "jugador"}
    return None
