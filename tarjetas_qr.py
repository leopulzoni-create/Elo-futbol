"""Agrega accesos a la plancha A3 aprobada para el Wrapped 2026."""

from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import RectangleObject
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas


TAMANO = (86 * mm, 54 * mm)
ANCHO, ALTO = TAMANO
IZQUIERDA = (A3[0] - 3 * ANCHO) / 2
BASE = (A3[1] - 6 * ALTO) / 2
TINTA, PAPEL, LINEA = map(HexColor, ("#17151B", "#F7F3EE", "#CEC5D1"))
LIMA, LILA, GRIS = map(HexColor, ("#D8F85F", "#DDD3FA", "#514B59"))


@dataclass(frozen=True)
class Tarjeta:
    fila: int
    columna: int
    nombre: str
    etiqueta: str
    dato: str
    detalle: str = ""


def _textos_por_celda(pagina):
    celdas = {}

    def recibir(text, cm, tm, _font, _size):
        texto = text.strip()
        if not texto:
            return
        col = round((cm[4] - IZQUIERDA) / ANCHO)
        fila = round((cm[5] - BASE) / ALTO)
        if (0 <= col < 3 and 0 <= fila < 6
                and abs(cm[4] - IZQUIERDA - col * ANCHO) < .03
                and abs(cm[5] - BASE - fila * ALTO) < .03):
            celdas.setdefault((fila, col), []).append((tm[4], tm[5], texto))

    pagina.extract_text(visitor_text=recibir)
    return celdas


def _dato(lineas, y, *, derecha=False):
    coincidencias = [texto for x, nivel, texto in lineas if abs(y - nivel) < .1
                     and (x >= 100 if derecha else x < 100)]
    return coincidencias[0] if coincidencias else ""


def _destacado(dorso, frente):
    titulo = _dato(dorso, 130)
    if titulo == "Duplas y cruces":
        return "Mejor compañero", _dato(dorso, 73), _dato(dorso, 74, derecha=True)
    if titulo == "Tu año mes a mes":
        mes, _, cantidad = _dato(dorso, 91).partition(" · ")
        return "Mayor asistencia", cantidad, mes
    if titulo == "Tu victoria más amplia":
        return "Victoria más amplia", _dato(dorso, 52) + " goles", _dato(dorso, 67, derecha=True)
    if titulo == "Tu año en ELO":
        return "Progreso en 2026", _dato(dorso, 74) + " ELO", ""
    if titulo == "Resumen de temporada":
        return "Temporada 2026", _dato(frente, 24) + " partidos", ""
    if titulo == "Temporada 2026":
        return "Temporada 2026", "Nos vemos en", "la cancha."
    raise ValueError("El dorso no coincide con la plancha personalizada de 2026.")


def leer_plancha(pdf):
    lector = PdfReader(BytesIO(pdf))
    if len(lector.pages) != 2 or any(
        pagina.rotation or abs(float(pagina.mediabox.width) - A3[0]) > .1
        or abs(float(pagina.mediabox.height) - A3[1]) > .1 for pagina in lector.pages
    ):
        raise ValueError("Subí la plancha personalizada con el frente y el dorso en A3 vertical.")
    frentes, dorsos = (_textos_por_celda(pagina) for pagina in lector.pages)
    tarjetas = []
    for (fila, columna), frente in sorted(frentes.items(), key=lambda celda: (-celda[0][0], celda[0][1])):
        nombre = _dato(frente, 84)
        if not nombre:
            continue
        dorso = dorsos.get((fila, 2 - columna), [])
        if _dato(dorso, 132, derecha=True) != nombre + " / 2026":
            raise ValueError(f"No coincide el frente con el dorso de {nombre}.")
        etiqueta, dato, detalle = _destacado(dorso, frente)
        if not dato.strip() or dato in (" ELO", " goles", " partidos"):
            raise ValueError(f"Falta el dato destacado de {nombre}.")
        tarjetas.append(Tarjeta(fila, columna, nombre, etiqueta, dato, detalle))
    if not tarjetas or len({t.nombre.casefold() for t in tarjetas}) != len(tarjetas):
        raise ValueError("No se pudo identificar a cada jugador una sola vez.")
    return lector, tarjetas


def _texto(c, x, y, valor, tamano, color=TINTA, bold=False, ancho=None, centro=False):
    font = "Helvetica-Bold" if bold else "Helvetica"
    if ancho and c.stringWidth(valor, font, tamano) > ancho:
        tamano *= ancho / c.stringWidth(valor, font, tamano)
    c.setFont(font, tamano)
    c.setFillColor(color)
    (c.drawCentredString if centro else c.drawString)(x, y, valor)


def _dorso(c, tarjeta, token, destino):
    c.setFillColor(PAPEL)
    c.rect(0, 0, ANCHO, ALTO, fill=1, stroke=0)
    c.setFillColor(LIMA if (tarjeta.fila + tarjeta.columna) % 2 else LILA)
    c.rect(0, ALTO - 27, ANCHO, 27, fill=1, stroke=0)
    _texto(c, 13, ALTO - 17, tarjeta.nombre, 13, bold=True, ancho=170)
    _texto(c, ANCHO - 48, ALTO - 16, "2026", 8, bold=True)
    c.setStrokeColor(LINEA)
    c.setLineWidth(.6)
    c.line(118, 12, 118, 115)
    _texto(c, 12, 101, tarjeta.etiqueta, 8, GRIS, bold=True, ancho=98)
    _texto(c, 12, 76, tarjeta.dato, 18, bold=True, ancho=99)
    _texto(c, 12, 58, tarjeta.detalle, 8, GRIS, ancho=99)
    _texto(c, 181, 111, "Estadísticas completas", 8, bold=True, centro=True)
    _texto(c, 181, 101, "en la app", 8, bold=True, centro=True)
    size = 31 * mm
    url = f"https://{destino}/?qr={token}"
    drawing = Drawing(size, size)
    drawing.add(QrCodeWidget(url, barLevel="M", barBorder=4, barWidth=size, barHeight=size))
    c.setFillColor(white)
    c.rect(181 - size / 2, 7, size, size, fill=1, stroke=0)
    renderPDF.draw(drawing, c, 181 - size / 2, 7)
    c.linkURL(url, (181 - size / 2, 7, 181 + size / 2, 7 + size), relative=1, thickness=0)


def generar_plancha(lector, tarjetas, tokens_por_nombre, destino):
    dorso = BytesIO()
    c = Canvas(dorso, pagesize=A3)
    _texto(c, IZQUIERDA, BASE + 6 * ALTO + 30, "FÚTBOL 126 / DORSOS / A3", 11, bold=True)
    _texto(c, IZQUIERDA, BASE + 6 * ALTO + 17, "86 × 54 mm · escala 100% · giro por borde largo", 7)
    c.setStrokeColor(TINTA)
    c.setLineWidth(.25)
    top = BASE + 6 * ALTO
    right = IZQUIERDA + 3 * ANCHO
    for i in range(4):
        x = IZQUIERDA + i * ANCHO
        c.line(x, BASE - 7, x, BASE - 1)
        c.line(x, top + 1, x, top + 7)
    for i in range(7):
        y = BASE + i * ALTO
        c.line(IZQUIERDA - 7, y, IZQUIERDA - 1, y)
        c.line(right + 1, y, right + 7, y)
    for tarjeta in tarjetas:
        c.saveState()
        c.translate(IZQUIERDA + (2 - tarjeta.columna) * ANCHO, BASE + tarjeta.fila * ALTO)
        _dorso(c, tarjeta, tokens_por_nombre[tarjeta.nombre], destino)
        c.restoreState()
    c.showPage()
    c.save()
    salida = BytesIO()
    writer = PdfWriter()
    writer.add_page(lector.pages[0])
    writer.add_page(PdfReader(dorso).pages[0])
    writer.write(salida)
    return salida.getvalue()


def generar_muestra(lector, tarjeta, token, destino):
    w, _ = landscape(A4)
    fx, bx, y = 33 * mm, 177 * mm, 78 * mm
    buffer = BytesIO()
    c = Canvas(buffer, pagesize=landscape(A4))
    _texto(c, fx, 166 * mm, f"Fútbol 126 / Prueba de {tarjeta.nombre}", 33, bold=True, ancho=w - 2 * fx)
    _texto(c, fx, 152 * mm, "Tamaño real · 86 × 54 mm", 12, GRIS)
    _texto(c, fx, 137 * mm, "FRENTE", 9, bold=True)
    _texto(c, bx, 137 * mm, "DORSO", 9, bold=True)
    c.saveState()
    c.translate(bx, y)
    _dorso(c, tarjeta, token, destino)
    c.restoreState()
    _texto(c, bx, y - 22, "Escaneá o tocá el QR para abrir la app.", 8, GRIS)
    c.showPage()
    c.save()
    muestra = PdfReader(buffer).pages[0]
    frente = lector.pages[0]
    x = IZQUIERDA + tarjeta.columna * ANCHO
    z = BASE + tarjeta.fila * ALTO
    frente.cropbox = RectangleObject((x, z, x + ANCHO, z + ALTO))
    muestra.merge_transformed_page(frente, Transformation().translate(fx - x, y - z))
    salida = BytesIO()
    writer = PdfWriter()
    writer.add_page(muestra)
    writer.write(salida)
    return salida.getvalue()
