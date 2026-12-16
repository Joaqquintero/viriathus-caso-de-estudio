# Viriathus · Sistema de gestión para una tienda de antigüedades

> Sistema completo, diseñado y desarrollado por mí de punta a punta, que usa a diario el equipo de **Viriathus · Objetos con historia**, una tienda de antigüedades y objetos de diseño en la Ciudad de México. Reemplazó planillas de Excel, papel y procesos a mano por una **página de gestión** y una **app instalable** que comparten la misma base de datos y se sincronizan con la **tienda en línea (Shopify)**.

**Este repositorio es un caso de estudio.** El código real es privado porque pertenece a la empresa. Acá se muestran el problema, la arquitectura, las funciones y las decisiones técnicas, sin datos sensibles del negocio (ver [Qué no se muestra](#qué-no-se-muestra-y-por-qué)).

---

## En números

| | |
|---|---|
| Piezas en el inventario | **~28,000**, cada una con ficha, fotos, precios y estado |
| Pedidos gestionados | **~3,000** desde que el sistema está en uso |
| Código | **~23,000 líneas de Python** (página) · **~4,500 líneas de JavaScript** (app + API) · Worker de Cloudflare |
| Módulos | **~45** en la página y **~25** funciones de servidor en la app |
| Usuarios | Ventas, inventario, logística, facturación y administración, cada uno con su rol |
| Integraciones | Supabase (Postgres + Storage), Shopify Admin API, Cloudflare Workers, Web Push, Telegram, Google Sheets |

---

## El problema

La tienda manejaba todo con Excel y papel:

- El inventario vivía en planillas: con miles de piezas únicas, buscar una pieza, saber si estaba disponible o a qué precio se había vendido llevaba tiempo y generaba errores.
- Las **ventas en tienda** y las de la **tienda en línea** no estaban conectadas, así que una misma pieza única se podía vender dos veces.
- Cotizaciones, pedidos, remisiones, rentas, consignaciones y pagos a proveedores se hacían a mano, sin registro de quién hizo qué.
- No había forma rápida de saber cuánto dinero había en cada cuenta ni cuánto se le debía a cada consignador.

## La solución

Dos aplicaciones sobre una sola base de datos, y la tienda en línea sincronizada en ambos sentidos:

```mermaid
flowchart LR
    subgraph Equipo
        PC["Página de gestión<br/>(computadora)"]
        CEL["App Viriathus<br/>(celular, PWA)"]
    end
    subgraph Clientes
        QR["QR de la etiqueta<br/>/p/&lt;modelo&gt;"]
        LINK["Enlaces de cotización<br/>y de firma"]
        TIENDA["Tienda en línea"]
    end

    PC -- "Python · Streamlit" --> DB[("Supabase<br/>Postgres + Storage")]
    CEL -- "Vercel Functions (Node)" --> DB
    QR --> CEL
    LINK --> CEL
    PC <-- "Admin API · sync en segundo plano" --> SHOP["Shopify"]
    CEL -- "agotado / disponible" --> SHOP
    TIENDA -- "carrito → WhatsApp" --> CF["Cloudflare Worker"]
    CF -- "Draft Order" --> SHOP
    DB -- "trigger (pg_net)" --> PUSH["Avisos push<br/>al celular"]
```

---

## Qué construí

### 1. Página de gestión (Python · Streamlit)

**Inventario**
- Búsqueda en 28,000 fichas por modelo o por palabras, sin importar acentos, con índices *trigram* en Postgres. Vista en tarjetas o en lista, filtros y orden por más reciente.
- Ficha completa por pieza: producto, consignación, compra y costos, con accesos directos por sección y un panel de foto con «Guardar» y «Cerrar» que acompaña el scroll.
- **Borradores automáticos:** lo que se escribe en una ficha se guarda en segundo plano, y si se cierra sin guardar, se ofrece recuperarlo.
- Alta manual, importación de Excel con validaciones y extracción de imágenes.
- **Etiquetas** con código de barras (Code 128) para impresora térmica y **QR** que lleva a la ficha pública de la pieza.

**Ventas**
- **Pedidos** con varios vendedores, cobros parciales, comprobantes de pago (foto del ticket o PDF), saldo, estado y comisiones.
- **Cotizaciones** que **apartan las piezas** por unos días (en el inventario y en Shopify) y las liberan solas al vencer. Se generan en PDF con fotos y se pasan a pedido con un clic.
- **Cotizaciones de enmarcado**: replican un cálculo que antes se hacía en Excel (objeto + marcos + utilidad), generan su propio PDF y se convierten en pedido.
- **Remisiones** de pedido y de cuenta corriente, con seguimiento por objeto (pendiente, en restauro, listo para entregar…).
- **Rentas** de piezas para producciones: retiro, días cobrados, garantía, devolución y PDF.
- **Firma del cliente** dibujada con el dedo en el celular, o **a distancia** con un enlace firmado que vence a los 3 días.
- **Por facturar:** arma las partidas tal como se capturan en el sistema de facturación, y **lee la Constancia de Situación Fiscal del SAT (PDF)** para sacar RFC, razón social, régimen y código postal (CFDI 4.0), todo en memoria.
- **Por cobrar:** antigüedad de saldos por cliente.

**Caudal (finanzas internas)**
- Movimientos de efectivo y transferencias por cuenta, con saldos.
- **Pendientes por pagar** separados en tres vistas: lo que ya se puede pagar, los **apartados** (plata ya separada) y las **consignaciones** sin vender. Una consignación pasa sola a «por pagar» cuando se vende.

**Shopify (sincronización en segundo plano)**
- **Ventas en línea → inventario:** un pedido pagado marca la pieza como vendida, uno anulado la devuelve, y se avisa si hay posible doble venta.
- **Nombre, descripción y precio, sincronizados en tres vías:** se guarda el último estado en que ambos lados coincidían, y por cada campo se sabe quién cambió y en qué dirección copiar, sin pisar cambios.
- **Disponibilidad:** cada 30 minutos compara el stock y avisa diferencias, sin cambiar nada solo.
- **Agotados al fondo:** en las colecciones elegidas, las piezas vendidas bajan solas al final.
- Creación de **borradores de producto** en Shopify desde una ficha.

**Casa Palacio (tienda departamental)**
- Alta de SKUs: a partir de los números de modelo arma el Excel **en el orden exacto de columnas de la plantilla del portal**, con una hoja «Revisar» que lista lo que le falta a cada ficha (peso, medidas, precio…).
- **Pedido en PDF** con foto, SKU y precio de cada pieza, y el total.

**Administración y control**
- **Roles y permisos** centralizados en un solo módulo.
- **Código personal de 4 dígitos por vendedor** para crear, editar, cobrar o cancelar, con bloqueo tras 5 intentos fallidos. Cada cambio queda registrado con autor.
- **Precios bloqueados:** los descuentos por encima de un límite requieren autorización y quedan registrados.
- Reportes de ventas, costos y utilidad, mensuales y anuales, más un capturador rápido de costos faltantes.
- **Sesión persistente:** no se cierra al suspender la compu o el celular.

### 2. App Viriathus (PWA · Vercel · JavaScript)

Una app instalable en el celular, sin pasar por la tienda de apps, pensada para el piso de venta:

- **Inventario** de consulta con fotos, estado y precios de venta. **Nunca llegan costos al teléfono:** el servidor los filtra.
- **Cotizar** desde el celular, con apartado de piezas y **enlace para el cliente** (`/c/<enlace>`) con firma criptográfica, para que no se pueda adivinar el de otro.
- **Firmar** pedidos y remisiones en la pantalla.
- **Comprobantes de pago:** la foto se reduce en el propio teléfono (~30 KB) antes de subirla.
- **Ficha pública de cada pieza** (`/p/<modelo>`), a la que lleva el QR de la etiqueta: datos en vivo, botón «Me interesa» por WhatsApp y vista previa con foto al compartir. Nunca muestra costos ni datos internos.
- **Avisos push** («Pedido por firmar», «por facturar», «cancelado») **implementados sin librerías**, con el módulo `crypto` de Node (VAPID + cifrado del mensaje). Los dispara un *trigger* de Postgres con `pg_net`.
- **Bot de compras por Telegram:** el administrador manda un audio o un texto contando una compra, y se agrega una fila a la planilla de compras.
- La llave de la base de datos **vive solo en el servidor**. El cliente habla con funciones propias que validan la sesión (cookie firmada).

### 3. Carrito de la tienda en línea (Shopify Liquid + Cloudflare Worker)

- El carrito cierra la venta **por WhatsApp** con un asesor, en vez de pasar por el checkout.
- El formulario pide los datos de envío o retiro en showroom, y la **constancia fiscal en PDF, que se lee en el navegador** para llenar los datos de facturación.
- Un **Worker de Cloudflare** crea el pedido como **Draft Order** en Shopify, con opción de **reservar la pieza 3 días**. Las reservas se reflejan en el inventario.

---

## Decisiones técnicas que destaco

| Desafío | Qué hice |
|---|---|
| **La página se ponía lenta** con varios usuarios a la vez | Armé una **bitácora de memoria y velocidad** que mide cada sección y cada tarea. Con los datos: navegación que carga **solo la sección elegida**, tareas pesadas (Shopify, proveedores) en **hilos de segundo plano compartidos** por todas las sesiones, borradores guardados sin bloquear y memorias de corto plazo con **invalidación central** cuando alguien guarda. |
| **Doble venta** entre la tienda física y la tienda en línea | Reservas y ventas actualizan el inventario y Shopify en el mismo paso. Las ventas en línea vuelven al inventario cada pocos minutos, y las diferencias se avisan en lugar de corregirse a ciegas. |
| **Editar en dos lados** (inventario y Shopify) sin pisar cambios | Sincronización de **tres vías** con una tabla del último estado acordado. |
| **Base de datos cerca del límite** del plan | Diagnóstico por tabla e índice: se borraron respaldos viejos y un índice *trigram* duplicado, y el filtro que lo usaba pasó a la columna normalizada. Resultado: de **~460 MB a ~265 MB**, sin perder funciones. |
| **Datos sensibles en el celular** | Ningún costo, consignación ni llave sale del servidor. Los enlaces públicos llevan firma y vencimiento. |
| **Trazabilidad** | Código por vendedor, registro de cambios y autorización explícita de descuentos. |
| **Continuidad del negocio** | Migración de todas las cuentas (base de datos, código y hosting) a cuentas de la empresa **sin cortar el servicio**: la nueva instancia se levantó en paralelo y la dirección se cambió al final, con vuelta atrás preparada. |
| **Documentos con diseño** | PDFs generados con ReportLab que replican los formatos que usaba la empresa: pedido, cotización, enmarcado, renta, remisión, etiquetas y pedido Casa Palacio. |

---

## Muestras de código

Fragmentos reales del sistema, **limpios y genéricos**: sin tablas, claves, nombres ni reglas del negocio. Cada uno funciona solo y trae una prueba al final.

| Archivo | Qué resuelve | Probarlo |
|---|---|---|
| [`segundo_plano.py`](muestras/segundo_plano.py) | Tareas periódicas en un hilo, compartidas por todas las sesiones: la página nunca espera a una API externa | `python segundo_plano.py` |
| [`sync_tres_vias.py`](muestras/sync_tres_vias.py) | Sincronización de tres vías campo por campo entre dos sistemas, con detección de conflictos | `python sync_tres_vias.py` |
| [`web_push.mjs`](muestras/web_push.mjs) | Notificaciones push **sin librerías**: cifrado RFC 8291 (ECDH + HKDF + AES-GCM) y firma VAPID (JWT ES256) | `node web_push.mjs` |
| [`lector_csf.py`](muestras/lector_csf.py) | Lectura de la Constancia de Situación Fiscal del SAT (PDF) → RFC, razón social, régimen y CP para CFDI 4.0 | `python lector_csf.py constancia.pdf` |
| [`etiquetas_code128.py`](muestras/etiquetas_code128.py) | Etiquetas para impresora térmica con Code 128 + QR; el texto se ajusta solo al espacio | `python etiquetas_code128.py` |
| [`bitacora.py`](muestras/bitacora.py) | Medición de tiempo, espera a la base de datos y memoria por sección, para encontrar cuellos de botella | `python bitacora.py` |

Requisitos: Python 3.10+ con `reportlab` y `pypdf`, y Node 18+.

## Documentos de ejemplo

PDFs generados **con el mismo código del sistema**, pero con **datos y fotos ficticios**:

| Documento | Qué muestra |
|---|---|
| [Cotización](ejemplos/ejemplo_cotizacion.pdf) | Tarjetas con foto, medidas, descuento por pieza, vigencia del apartado |
| [Pedido](ejemplos/ejemplo_pedido.pdf) | Formato de pedido con entrega, facturación, anticipo y saldo |
| [Cotización de enmarcado](ejemplos/ejemplo_enmarcado.pdf) | Foto del objeto y del marco, desglose de IVA y condiciones |
| [Pedido a tienda departamental](ejemplos/ejemplo_pedido_tienda_departamental.pdf) | Piezas con SKU del cliente y total |
| [Etiquetas](ejemplos/ejemplo_etiquetas.pdf) | Etiquetas de rollo 29 × 90 mm con Code 128, QR y precio |

---

## Tecnologías

**Backend y datos:** Python · Streamlit · PostgreSQL (Supabase) · PostgREST · Supabase Storage · `pg_trgm` · `pg_net` · triggers
**App:** JavaScript (ES modules) · Vercel Serverless Functions (Node) · PWA (Service Worker, Web Push / VAPID)
**Integraciones:** Shopify Admin API · Shopify Liquid · Cloudflare Workers · Telegram Bot API · Google Sheets
**Documentos:** ReportLab (PDF) · openpyxl (Excel) · Code 128 / QR · lectura de PDF del SAT
**Herramientas:** Git / GitHub · Playwright (pruebas de interfaz) · VS Code

---

## Capturas

> Las capturas usan **datos de ejemplo** o tienen tapados los nombres de clientes, precios y costos.

| | |
|---|---|
| ![Consultar / Buscar](docs/capturas/buscar.png) | ![Ficha de producto](docs/capturas/ficha.png) |
| Búsqueda en tarjetas | Ficha con panel de foto fijo |
| ![Cotización en PDF](docs/capturas/cotizacion_pdf.png) | ![App en el celular](docs/capturas/app.png) |
| Cotización en PDF | App instalable |
| ![Caudal](docs/capturas/caudal.png) | ![Ficha pública con QR](docs/capturas/ficha_publica.png) |
| Caudal: por pagar, apartados y consignaciones | Ficha pública a la que lleva el QR |

---

## Qué no se muestra y por qué

El sistema está en producción y es propiedad de la empresa, así que este caso de estudio **no incluye**:

- **El código fuente**, que está en repositorios privados.
- **Credenciales, direcciones de servicios o configuración.**
- **Datos de clientes, proveedores o empleados**: nombres, teléfonos, montos.
- **Precios, costos, márgenes y fórmulas de cálculo** del negocio.
- **Estructura detallada de la base de datos.**

Si querés ver partes concretas del código o una demo en vivo, puedo mostrarlas en una llamada.

---

## Sobre mí

**Joaquín** · Desarrollador - Diseñador

Diseñé, programé, desplegué y mantengo este sistema: desde hablar con el equipo para entender cada proceso hasta la base de datos, las integraciones, la interfaz y el soporte diario.

