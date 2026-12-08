#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Asistente de Impresión — Monografías en línea (v1.1)
====================================================
Programa local que el suscriptor instala en su computadora. Permite que la
tienda le mande impresiones LIMPIAS directo a su impresora, sin que el archivo
pase por el navegador, sin diálogo de impresión y sin dejar copia guardable.

Cómo funciona:
  1. El asistente escucha en http://127.0.0.1:18123 (solo en esta computadora).
  2. La página de la tienda lo detecta con GET /estado.
  3. La tienda le pregunta las impresoras disponibles con GET /impresoras
     y el comprador elige en cuál imprimir.
  4. Al imprimir, la tienda le manda el trabajo por POST /imprimir con las
     páginas en base64, el folio y la impresora elegida.
  5. El asistente imprime DIRECTO y en silencio:
     - Windows: dibuja cada página en la impresora elegida por GDI
       (sin abrir ningún programa, sin diálogo y sin crear archivos).
     - macOS / Linux: manda el documento a la cola de impresión (lp)
       con un archivo temporal que se borra al terminar.
     En modo "demo" (solo pruebas) guarda el PDF resultante y lo abre,
     para ver cómo saldría sin gastar papel.

Requisitos: Python 3.8+. En Windows, el ejecutable instalable ya incluye
las librerías de impresión (pywin32 y Pillow); si se corre el .py directo
en Windows hacen falta `pip install pywin32 pillow`.
Uso:  python asistente-impresion.py
En Windows puedes usar el archivo «iniciar-asistente.bat» (doble clic).
"""

import base64
import json
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PUERTO = 18123
VERSION = "1.1"

# "real" = imprime directo en la impresora elegida (o la predeterminada).
# "demo" = guarda el PDF resultante y lo abre (para pruebas sin gastar papel).
# Se puede forzar con la variable de entorno ASISTENTE_MODO=demo.
MODO_IMPRESION = os.environ.get("ASISTENTE_MODO", "real").strip().lower()

CARPETA_SALIDA = os.path.join(os.path.expanduser("~"), "Impresiones-Monografias")
LOG = os.path.join(CARPETA_SALIDA, "asistente.log")


def registrar(texto):
    linea = "[%s] %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), texto)
    print(linea, flush=True)
    try:
        os.makedirs(CARPETA_SALIDA, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(linea + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- PNG -> RGB
def png_a_rgb(datos):
    """Decodifica un PNG (8 bits, sin entrelazado) a píxeles RGB crudos."""
    if datos[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("No es un PNG válido")
    pos = 8
    idat = b""
    ancho = alto = color = None
    while pos < len(datos):
        largo = struct.unpack(">I", datos[pos:pos + 4])[0]
        tipo = datos[pos + 4:pos + 8]
        cuerpo = datos[pos + 8:pos + 8 + largo]
        if tipo == b"IHDR":
            ancho, alto, bits, color, _comp, _filtro, entrelazado = struct.unpack(">IIBBBBB", cuerpo)
            if bits != 8 or entrelazado != 0:
                raise ValueError("PNG no soportado (se espera 8 bits sin entrelazado)")
        elif tipo == b"IDAT":
            idat += cuerpo
        elif tipo == b"IEND":
            break
        pos += 12 + largo
    canales = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    crudo = zlib.decompress(idat)
    bpp = canales
    fila_bytes = ancho * canales
    salida = bytearray()
    previa = bytearray(fila_bytes)
    p = 0
    for _y in range(alto):
        filtro = crudo[p]
        fila = bytearray(crudo[p + 1:p + 1 + fila_bytes])
        p += 1 + fila_bytes
        if filtro == 1:
            for i in range(bpp, fila_bytes):
                fila[i] = (fila[i] + fila[i - bpp]) & 0xFF
        elif filtro == 2:
            for i in range(fila_bytes):
                fila[i] = (fila[i] + previa[i]) & 0xFF
        elif filtro == 3:
            for i in range(fila_bytes):
                izq = fila[i - bpp] if i >= bpp else 0
                fila[i] = (fila[i] + ((izq + previa[i]) >> 1)) & 0xFF
        elif filtro == 4:
            for i in range(fila_bytes):
                a = fila[i - bpp] if i >= bpp else 0
                b = previa[i]
                c = previa[i - bpp] if i >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                predictor = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                fila[i] = (fila[i] + predictor) & 0xFF
        previa = fila
        if canales == 3:
            salida += fila
        elif canales == 1:
            for i in range(ancho):
                v = fila[i]
                salida += bytes((v, v, v))
        elif canales == 4:
            for i in range(ancho):
                salida += fila[i * 4:i * 4 + 3]
        elif canales == 2:
            for i in range(ancho):
                v = fila[i * 2]
                salida += bytes((v, v, v))
    return ancho, alto, bytes(salida)


# ---------------------------------------------------------------- armado PDF
def escapar_pdf(texto):
    return texto.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def construir_pdf(paginas_rgb, folio):
    """Arma un PDF tamaño Carta con una imagen por página y el folio al pie."""
    ANCHO_PT, ALTO_PT, MARGEN = 612, 792, 36
    objetos = []  # (numero, bytes)

    n = len(paginas_rgb)
    # Objetos fijos: 1=catálogo, 2=páginas, 3=fuente. Por página: imagen, contenido, página.
    def num_img(i): return 4 + i * 3
    def num_cont(i): return 5 + i * 3
    def num_pag(i): return 6 + i * 3

    kids = " ".join("%d 0 R" % num_pag(i) for i in range(n))
    objetos.append((1, b"<< /Type /Catalog /Pages 2 0 R >>"))
    objetos.append((2, ("<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, n)).encode("latin-1")))
    objetos.append((3, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"))

    for i, (ancho, alto, rgb) in enumerate(paginas_rgb):
        comp = zlib.compress(rgb)
        objetos.append((num_img(i),
                        ("<< /Type /XObject /Subtype /Image /Width %d /Height %d "
                         "/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode "
                         "/Length %d >>" % (ancho, alto, len(comp))).encode("latin-1")
                        + b"\nstream\n" + comp + b"\nendstream"))
        escala = min((ANCHO_PT - 2 * MARGEN) / ancho, (ALTO_PT - 2 * MARGEN - 18) / alto)
        w = ancho * escala
        h = alto * escala
        x = (ANCHO_PT - w) / 2
        y = (ALTO_PT - h) / 2 + 9
        contenido = ("q %.2f 0 0 %.2f %.2f %.2f cm /Im%d Do Q\n"
                     "BT /F1 8 Tf %.2f 24 Td (%s) Tj ET"
                     % (w, h, x, y, i, x, escapar_pdf(folio))).encode("latin-1")
        objetos.append((num_cont(i),
                        ("<< /Length %d >>" % len(contenido)).encode("latin-1")
                        + b"\nstream\n" + contenido + b"\nendstream"))
        objetos.append((num_pag(i),
                        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
                         "/Resources << /XObject << /Im%d %d 0 R >> /Font << /F1 3 0 R >> >> "
                         "/Contents %d 0 R >>"
                         % (ANCHO_PT, ALTO_PT, i, num_img(i), num_cont(i))).encode("latin-1")))

    total = max(num for num, _ in objetos) + 1
    salida = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for num, cuerpo in sorted(objetos):
        offsets[num] = len(salida)
        salida += ("%d 0 obj\n" % num).encode("latin-1") + cuerpo + b"\nendobj\n"
    inicio_xref = len(salida)
    salida += ("xref\n0 %d\n" % total).encode("latin-1")
    salida += b"0000000000 65535 f \n"
    for num in range(1, total):
        salida += ("%010d 00000 n \n" % offsets[num]).encode("latin-1")
    salida += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF"
               % (total, inicio_xref)).encode("latin-1")
    return bytes(salida)


# -------------------------------------------------------------- impresoras
def listar_impresoras():
    """Devuelve (lista_de_nombres, nombre_predeterminada_o_None)."""
    try:
        if sys.platform.startswith("win"):
            import win32print
            banderas = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
            nombres = []
            for tup in win32print.EnumPrinters(banderas):
                nombre = tup[2]
                if nombre and nombre not in nombres:
                    nombres.append(nombre)
            try:
                predeterminada = win32print.GetDefaultPrinter()
            except Exception:  # noqa: BLE001
                predeterminada = nombres[0] if nombres else None
            return nombres, predeterminada
        salida = subprocess.run(["lpstat", "-p"], capture_output=True, text=True,
                                timeout=10).stdout
        nombres = []
        for linea in salida.splitlines():
            if linea.startswith("printer "):
                partes = linea.split()
                if len(partes) >= 2 and partes[1] not in nombres:
                    nombres.append(partes[1])
        predeterminada = None
        salida_d = subprocess.run(["lpstat", "-d"], capture_output=True, text=True,
                                  timeout=10).stdout.strip()
        if ":" in salida_d:
            candidata = salida_d.split(":", 1)[1].strip()
            if candidata in nombres:
                predeterminada = candidata
        if predeterminada is None and nombres:
            predeterminada = nombres[0]
        return nombres, predeterminada
    except Exception as e:  # noqa: BLE001
        registrar("No se pudieron listar las impresoras: %s" % e)
        return [], None


# ------------------------------------------------------------------- imprimir
def _imprimir_windows_gdi(paginas_rgb, folio, impresora):
    """Impresión directa y silenciosa en Windows por GDI (pywin32 + Pillow).

    No abre ningún programa, no muestra diálogo y no crea archivos.
    """
    import win32print
    import win32ui
    from PIL import Image, ImageWin

    nombre = impresora or win32print.GetDefaultPrinter()
    dc = win32ui.CreateDC()
    dc.CreatePrinterDC(nombre)
    ancho_px = dc.GetDeviceCaps(8)    # HORZRES: ancho imprimible en píxeles
    alto_px = dc.GetDeviceCaps(10)    # VERTRES: alto imprimible en píxeles
    dc.StartDoc("Monografias - %s" % folio)
    try:
        for (ancho, alto, rgb) in paginas_rgb:
            img = Image.frombytes("RGB", (ancho, alto), rgb)
            escala = min(ancho_px / ancho, alto_px / alto)
            nw, nh = max(1, int(ancho * escala)), max(1, int(alto * escala))
            x = (ancho_px - nw) // 2
            y = (alto_px - nh) // 2
            dc.StartPage()
            ImageWin.Dib(img).draw(dc.GetHandleOutput(), (x, y, x + nw, y + nh))
            try:
                dc.TextOut(x, min(y + nh + 24, alto_px - 40), folio)
            except Exception:  # noqa: BLE001
                pass
            dc.EndPage()
        dc.EndDoc()
    finally:
        dc.DeleteDC()
    return nombre


def _imprimir_con_lp(pdf_bytes, impresora):
    """macOS/Linux: manda el PDF a la cola con lp y borra el temporal."""
    fd, ruta = tempfile.mkstemp(prefix="monografias-", suffix=".pdf")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(pdf_bytes)
        comando = ["lp"]
        if impresora:
            comando += ["-d", impresora]
        comando.append(ruta)
        subprocess.run(comando, timeout=60, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        try:
            os.remove(ruta)
        except OSError:
            pass


def imprimir_trabajo(paginas_rgb, pdf_bytes, folio, impresora):
    """Imprime según el modo. Devuelve el nombre de la impresora usada."""
    if MODO_IMPRESION == "demo":
        os.makedirs(CARPETA_SALIDA, exist_ok=True)
        nombre_arch = "impresion-%s.pdf" % folio.replace(" ", "_").replace(":", "").replace("/", "-")
        ruta = os.path.join(CARPETA_SALIDA, nombre_arch)
        with open(ruta, "wb") as f:
            f.write(pdf_bytes)
        registrar("MODO DEMO: documento guardado como saldría de la impresora: %s" % ruta)
        try:
            if sys.platform.startswith("win"):
                os.startfile(ruta)  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.run(["open", ruta], check=False)
            else:
                subprocess.run(["xdg-open", ruta], check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:  # noqa: BLE001
            pass
        return "(modo demo, sin impresora)"

    if sys.platform.startswith("win"):
        try:
            nombre = _imprimir_windows_gdi(paginas_rgb, folio, impresora)
            registrar("Trabajo impreso directo en «%s»: %s" % (nombre, folio))
            return nombre
        except ImportError:
            registrar("Faltan pywin32/Pillow en este equipo; se usa el respaldo por PDF.")
            _nombres, predeterminada = listar_impresoras()
            nombre = impresora or predeterminada or "predeterminada"
            fd, ruta = tempfile.mkstemp(prefix="monografias-", suffix=".pdf")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(pdf_bytes)
                subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Start-Process -FilePath '%s' -Verb PrintTo" % ruta],
                               timeout=60, check=False)
            finally:
                try:
                    os.remove(ruta)
                except OSError:
                    pass
            registrar("Trabajo enviado (respaldo) a «%s»: %s" % (nombre, folio))
            return nombre

    _imprimir_con_lp(pdf_bytes, impresora)
    _nombres, predeterminada = listar_impresoras()
    nombre = impresora or predeterminada or "predeterminada"
    registrar("Trabajo enviado a la cola de «%s»: %s" % (nombre, folio))
    return nombre


# ------------------------------------------------------------------- servidor
class Manejador(BaseHTTPRequestHandler):
    def _cabeceras(self, tipo="application/json"):
        self.send_header("Content-Type", tipo)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def _responder_json(self, codigo, objeto):
        cuerpo = json.dumps(objeto).encode("utf-8")
        self.send_response(codigo)
        self._cabeceras()
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cabeceras()
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/estado"):
            self._responder_json(200, {"asistente": "Monografias", "estado": "activo",
                                       "version": VERSION, "modo": MODO_IMPRESION})
        elif self.path.startswith("/impresoras"):
            nombres, predeterminada = listar_impresoras()
            self._responder_json(200, {
                "impresoras": [{"nombre": n, "predeterminada": n == predeterminada}
                               for n in nombres],
                "predeterminada": predeterminada})
        elif self.path in ("/", "/index.html"):
            html = ("<!DOCTYPE html><html lang='es'><meta charset='utf-8'>"
                    "<title>Asistente de Impresión</title>"
                    "<body style='font-family:sans-serif;text-align:center;padding:40px'>"
                    "<h1>🖨 Asistente de Impresión — ACTIVO</h1>"
                    "<p>Monografías en línea · puerto %d · versión %s · modo %s</p>"
                    "<p>Ya puedes volver a la tienda e imprimir por el canal directo.</p>"
                    "</body></html>" % (PUERTO, VERSION, MODO_IMPRESION)).encode("utf-8")
            self.send_response(200)
            self._cabeceras("text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        else:
            self.send_response(404)
            self._cabeceras()
            self.end_headers()

    def do_POST(self):
        if not self.path.startswith("/imprimir"):
            self.send_response(404)
            self._cabeceras()
            self.end_headers()
            return
        try:
            largo = int(self.headers.get("Content-Length", "0"))
            datos = json.loads(self.rfile.read(largo).decode("utf-8"))
            folio = str(datos.get("folio", "SIN-FOLIO"))
            impresora = datos.get("impresora") or None
            paginas_b64 = datos.get("paginasBase64", [])
            if not paginas_b64:
                raise ValueError("El trabajo no trae páginas")
            paginas_rgb = [png_a_rgb(base64.b64decode(p)) for p in paginas_b64]
            pdf = construir_pdf(paginas_rgb, folio)
            registrar("Trabajo recibido: %s (%d páginas)" % (folio, len(paginas_rgb)))
            nombre_usada = imprimir_trabajo(paginas_rgb, pdf, folio, impresora)
            self._responder_json(200, {"ok": True, "folio": folio,
                                       "paginas": len(paginas_rgb),
                                       "impresora": nombre_usada,
                                       "modo": MODO_IMPRESION})
        except Exception as e:  # noqa: BLE001
            registrar("ERROR en trabajo de impresión: %s" % e)
            self._responder_json(400, {"ok": False, "error": str(e)})

    def log_message(self, _formato, *_args):
        pass  # silencio: el registro propio va a consola y al log


def main():
    os.makedirs(CARPETA_SALIDA, exist_ok=True)
    servidor = ThreadingHTTPServer(("127.0.0.1", PUERTO), Manejador)
    registrar("Asistente de Impresión v%s iniciado en http://127.0.0.1:%d (modo %s)"
              % (VERSION, PUERTO, MODO_IMPRESION))
    print("Deja esta ventana abierta mientras usas la tienda. Ctrl+C para salir.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nAsistente detenido.")


if __name__ == "__main__":
    main()
