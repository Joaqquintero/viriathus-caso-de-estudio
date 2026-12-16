"""
Sincronización de «tres vías» entre dos sistemas que se editan por separado
(por ejemplo, un inventario propio y una tienda en línea), campo por campo.

Problema: el mismo producto se puede editar en los dos lados. Si se copia siempre de A a B, se pisan
los cambios hechos en B; si se copia «el más nuevo», un cambio sin querer borra uno bueno.

Solución: se guarda una «foto» del último valor en el que AMBOS lados coincidían. Para cada campo:
  * cambió solo en la tienda          -> se TRAE al inventario;
  * cambió solo en el inventario      -> se ENVÍA a la tienda;
  * cambió en los dos y quedó igual   -> solo se actualiza la foto;
  * cambió en los dos y es distinto   -> CONFLICTO: no se toca nada y una persona elige;
  * nunca se copia un valor vacío (ni un precio en 0) de un lado al otro.

La lógica es pura (sin base de datos ni API), así que se prueba sola: ver el bloque de abajo.
"""
import re

CAMPOS = ("nombre", "descripcion", "precio")
NUMERICOS = {"precio"}


def _num(v):
    try:
        return float(str(v).replace("$", "").replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def normalizar(campo, v):
    """Valor comparable: los números redondeados y los textos sin espacios de más."""
    if campo in NUMERICOS:
        return round(_num(v), 2)
    return re.sub(r"\s+", " ", str(v or "")).strip()


def vacio(campo, v):
    return v <= 0 if campo in NUMERICOS else not v


def decidir(foto, inventario, tienda, campos=CAMPOS):
    """Devuelve {campo: (acción, valor)} solo para los campos con algo que hacer.
    acción ∈ {"foto", "traer", "enviar", "conflicto"}. `foto` es None si nunca se sincronizó."""
    acciones = {}
    for c in campos:
        i, t = normalizar(c, inventario[c]), normalizar(c, tienda[c])
        f = None if not foto or foto.get(c) is None else normalizar(c, foto[c])

        if f is None:                                    # primera vez: no hay historia
            if i == t:
                acciones[c] = ("foto", t)
            elif vacio(c, i) and not vacio(c, t):
                acciones[c] = ("traer", tienda[c])
            elif vacio(c, t) and not vacio(c, i):
                acciones[c] = ("enviar", inventario[c])
            elif not vacio(c, i) and not vacio(c, t):
                acciones[c] = ("conflicto", {"inventario": inventario[c], "tienda": tienda[c]})
            continue

        cambio_inv, cambio_tienda = i != f, t != f
        if cambio_inv and cambio_tienda:
            acciones[c] = ("foto", t) if i == t else ("conflicto", {"inventario": inventario[c], "tienda": tienda[c]})
        elif cambio_tienda and not vacio(c, t):
            acciones[c] = ("traer", tienda[c])
        elif cambio_inv and not vacio(c, i):
            acciones[c] = ("enviar", inventario[c])
    return acciones


if __name__ == "__main__":
    foto = {"nombre": "Lámpara de bronce", "descripcion": "Años 50", "precio": 1000}
    casos = {
        "Cambió el precio solo en la tienda": (
            {"nombre": "Lámpara de bronce", "descripcion": "Años 50", "precio": 1000},
            {"nombre": "Lámpara de bronce", "descripcion": "Años 50", "precio": 1200}),
        "Cambió el nombre solo en el inventario": (
            {"nombre": "Lámpara de bronce francesa", "descripcion": "Años 50", "precio": 1000},
            {"nombre": "Lámpara de bronce", "descripcion": "Años 50", "precio": 1000}),
        "Cambiaron los dos, distinto (conflicto)": (
            {"nombre": "Lámpara A", "descripcion": "Años 50", "precio": 1000},
            {"nombre": "Lámpara B", "descripcion": "Años 50", "precio": 1000}),
        "La tienda quedó con precio 0 (no se copia)": (
            {"nombre": "Lámpara de bronce", "descripcion": "Años 50", "precio": 1000},
            {"nombre": "Lámpara de bronce", "descripcion": "Años 50", "precio": 0}),
    }
    for titulo, (inv, tienda) in casos.items():
        print(f"{titulo}:\n   {decidir(foto, inv, tienda) or 'nada que hacer'}")
