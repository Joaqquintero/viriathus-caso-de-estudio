"""
Etiquetas para impresora térmica (Brother QL) con CÓDIGO DE BARRAS Code 128 y QR.

Cada etiqueta, horizontal sobre el rollo:
  * a la izquierda, un QR que lleva a la ficha pública de la pieza (/p/<modelo>);
  * a la derecha, el nombre (la letra se achica sola hasta que entra), el código de barras para cobrar
    con lector, y abajo el número de modelo y el precio.
El PDF sale del tamaño exacto del rollo, una página por etiqueta, girado 90° para la impresora.

Requiere `reportlab`.  Prueba:  python etiquetas_code128.py   (genera ejemplo_etiquetas.pdf)
"""
import io
from urllib.parse import quote, urlparse

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import code128, qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

# Rollos: (ancho del papel, largo) en mm.
ROLLOS = {
    "DK-11201 · 29 × 90 mm (recomendado)": (29.0, 90.0),
    "DK-11209 · 29 × 62 mm": (29.0, 62.0),
    "DK-11204 · 17 × 54 mm": (17.0, 54.0),
    "DK-11202 · 62 × 100 mm": (62.0, 100.0),
}
LIMITE_ETIQUETAS = 500
TAM_PRECIO = 10.0      # tamaño del precio en la etiqueta (pt)
MARGEN_MM = 2.5        # margen que la impresora no imprime, por lado (ajustable en pantalla)


def modelo_valido(m):
    """Code 128 solo admite ASCII imprimible (sin acentos ni ñ)."""
    return bool(m) and all(32 <= ord(ch) <= 126 for ch in m)


def _url_qr(url_base, modelo, modo="modelo"):
    """Dirección del QR según el modo:
      "inicio" → solo la página principal del sitio (scheme://dominio/)
      "exacta" → la dirección tal como se escribió, sin tocarla
      "modelo" → la base + el modelo (si la base trae {modelo} se sustituye; si no, se agrega al final)"""
    if modo == "inicio":
        u = urlparse(url_base)
        return f"{u.scheme or 'https'}://{u.netloc}/" if u.netloc else url_base
    if modo == "exacta":
        return url_base
    seguro = quote(modelo, safe="")
    return url_base.replace("{modelo}", seguro) if "{modelo}" in url_base else url_base + seguro


def _dibujar_qr(c, texto, x, y, lado):
    w = qr.QrCodeWidget(texto, barLevel="M", barBorder=0)
    x0, y0, x1, y1 = w.getBounds()
    d = Drawing(lado, lado, transform=[lado / (x1 - x0), 0, 0, lado / (y1 - y0), 0, 0])
    d.add(w)
    renderPDF.draw(d, c, x, y)


def _lineas(c, texto, fuente, tam, ancho, max_lineas):
    """Parte el texto en hasta max_lineas líneas que quepan en `ancho`; recorta con «…» si sobra."""
    lineas = simpleSplit(texto, fuente, tam, ancho)
    if len(lineas) > max_lineas:
        lineas = lineas[:max_lineas]
        ult = lineas[-1]
        while ult and c.stringWidth(ult + "…", fuente, tam) > ancho:
            ult = ult[:-1]
        lineas[-1] = ult.rstrip() + "…"
    return lineas


def _texto_que_quepa(c, texto, fuente, tam_max, tam_min, ancho, alto, interlineado=1.15):
    """El tamaño de letra más grande (entre tam_max y tam_min) con el que `texto` cabe en ancho × alto.
    Si ni con tam_min cabe, recorta con «…». Devuelve (tamaño, líneas)."""
    tam = tam_max
    while True:
        lineas = simpleSplit(texto, fuente, tam, ancho)
        if len(lineas) * tam * interlineado <= alto or tam <= tam_min:
            break
        tam = round(tam - 0.25, 2)
    max_lin = max(1, int(alto // (tam * interlineado)))
    if len(lineas) > max_lin:
        lineas = _lineas(c, texto, fuente, tam, ancho, max_lin)
    return tam, lineas


def _dibujar_etiqueta(c, W, H, modelo, nombre=None, precio=None, qr_texto="", margen_mm=MARGEN_MM,
                      barra_mm=0.339, alto_barra_mm=7.0, tam_nombre=7.0):
    """Etiqueta horizontal de W × H (puntos), origen abajo a la izquierda:

        ┌──────────┬───────────────────────────────┐
        │          │   Nombre del producto, hasta   │
        │    QR    │   donde quepa (se achica solo) │
        │          │   ║║│║║│║│║║║│║║│║║│║║│║║│║    │
        │          │   24189          Precio: $3,490│
        └──────────┴───────────────────────────────┘
    Sin QR, la columna de la derecha ocupa todo el ancho."""
    m = margen_mm * mm
    x0, y0 = m, m
    iw, ih = W - 2 * m, H - 2 * m                       # zona imprimible
    if qr_texto:
        lado = min(ih, iw * 0.30)
        _dibujar_qr(c, qr_texto, x0, y0 + (ih - lado) / 2.0, lado)
        gap = max(3 * mm, iw * 0.06)
        rx, rw = x0 + lado + gap, iw - lado - gap       # columna derecha
    else:
        rx, rw = x0, iw
    cx = rx + rw / 2.0

    # Abajo: modelo a la izquierda y precio a la derecha (misma línea)
    # El precio va en negritas a 11 pt; si no cabe junto al modelo, primero se achica el modelo
    # y solo en etiquetas muy chicas se achica también el precio.
    tam_mod = min(7.5, ih * 0.20)
    txt_p = f"Precio: ${precio:,.2f}" if precio else ""
    tam_pre = min(TAM_PRECIO, ih * 0.32) if txt_p else 0.0     # en rollos chicos, más chico

    def ancho_pie():
        return (c.stringWidth(modelo, "Helvetica", tam_mod)
                + (c.stringWidth(txt_p, "Helvetica-Bold", tam_pre) if txt_p else 0) + 2 * mm)
    while tam_mod > 4.5 and ancho_pie() > rw:
        tam_mod -= 0.25
    while txt_p and tam_pre > 4.5 and ancho_pie() > rw:
        tam_pre -= 0.25
    c.setFont("Helvetica", tam_mod)
    c.drawString(rx, y0 + 0.2 * mm, modelo)
    if txt_p:
        c.setFont("Helvetica-Bold", tam_pre)               # el precio, en negritas
        c.drawRightString(rx + rw, y0 + 0.2 * mm, txt_p)
    tam_pie = max(tam_mod, tam_pre)
    y = y0 + tam_pie + 0.9 * mm                         # base del código de barras

    # Código de barras: lo más alto que permita dejar lugar para 2 renglones de texto arriba
    dos_renglones = 2 * 5.5 * 1.15 + 0.8 * mm if nombre else 0.0
    alto_b = min(alto_barra_mm * mm, max((y0 + ih) - y - dos_renglones - 0.8 * mm, 5 * mm))
    bw = barra_mm
    while True:
        b = code128.Code128(modelo, barHeight=alto_b, barWidth=bw * mm, quiet=False)
        if b.width <= rw or bw <= 0.2:
            break
        bw = round(bw - 0.021, 3)
    b.drawOn(c, cx - b.width / 2.0, y)
    y += alto_b + 0.8 * mm

    # Arriba: el texto, centrado, del tamaño más grande con el que entra todo
    if nombre:
        alto_txt = (y0 + ih) - y
        tam, lineas = _texto_que_quepa(c, nombre, "Helvetica", tam_nombre, 4.5, rw, alto_txt)
        paso = tam * 1.15
        bloque = len(lineas) * paso
        ytxt = y + (alto_txt - bloque) / 2.0 + bloque - tam      # centrado en el espacio libre
        c.setFont("Helvetica", tam)
        for t in lineas:
            c.drawCentredString(cx, ytxt, t)
            ytxt -= paso
    return bw


def generar_pdf_etiquetas(modelos, rollo, copias=1, girar_180=False, datos=None, margen_mm=MARGEN_MM,
                          url_base="", barra_mm=0.339, alto_barra_mm=7.0, mostrar_nombre=True, mostrar_precio=False,
                          qr_modo="modelo", tam_nombre=7.0):
    """PDF con una página por etiqueta, del tamaño exacto del rollo (ancho × largo, vertical).
    El diseño es horizontal (se lee con el rollo largo en horizontal) y se gira 90° para el papel.
    datos = {modelo: {"nombre": ..., "precio": ...}}. Devuelve bytes."""
    ancho, largo = ROLLOS[rollo]
    pw, ph = ancho * mm, largo * mm
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(pw, ph))
    c.setTitle("Etiquetas")
    for m in modelos:
        d = (datos or {}).get(m, {})
        nombre = d.get("nombre") if mostrar_nombre else None
        precio = d.get("precio") if (mostrar_precio and d.get("precio")) else None
        qr_texto = _url_qr(url_base, m, qr_modo) if url_base else ""
        for _ in range(max(1, int(copias))):
            c.saveState()
            if girar_180:
                c.translate(0, ph)
                c.rotate(-90)
            else:
                c.translate(pw, 0)
                c.rotate(90)
            _dibujar_etiqueta(c, ph, pw, m, nombre, precio, qr_texto, margen_mm, barra_mm, alto_barra_mm, tam_nombre)
            c.restoreState()
            c.showPage()
    c.save()
    return buf.getvalue()


if __name__ == "__main__":
    datos = {"10421": {"nombre": "Lámpara de mesa de bronce, Francia ca. 1950", "precio": 4890},
             "10422": {"nombre": "Par de sillas Thonet", "precio": 12500},
             "10423": {"nombre": "Espejo veneciano biselado con marco tallado a mano", "precio": 8750}}
    pdf = generar_pdf_etiquetas(list(datos), "DK-11201 · 29 × 90 mm (recomendado)", datos=datos,
                                url_base="https://tienda-ejemplo.com/p/", mostrar_precio=True)
    with open("ejemplo_etiquetas.pdf", "wb") as f:
        f.write(pdf)
    print("Listo: ejemplo_etiquetas.pdf")
