#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Asistente de Impresión — Monografías en línea
==============================================
Programa local que el suscriptor instala en su computadora. Permite que la
tienda le mande impresiones LIMPIAS directo a su impresora, sin que el archivo
pase por el navegador, sin diálogo de impresión y sin dejar copia guardable.

Cómo funciona:
  1. El asistente escucha en http://127.0.0.1:18123 (solo en esta computadora).
  2. La página de la tienda lo detecta con GET /estado.
  3. Al imprimir, la tienda le manda el trabajo por POST /imprimir con las
     páginas en base64 y el folio registrado en el servidor.
  4. El asistente arma el documento y lo manda a imprimir (o, en modo demo,
     lo guarda como PDF en la carpeta «Impresiones-Monografias» y lo abre,
     para que se vea el resultado tal como saldría de la impresora).

Requisitos: Python 3.8+ (sin librerías externas).
Uso:  python asistente-impresion.py
En Windows puedes usar el archivo «iniciar-asistente.bat» (doble clic).
"""

import base64
import json
import os
import struct
import subprocess
import sys
import zlib
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PUERTO = 18123

# "demo" = guarda el PDF resultante y lo abre (para ver cómo saldría).
# "real" = lo manda a la impresora predeterminada del sistema.
MODO_IMPRESION = "demo"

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


# ------------------------------------------------------------------- imprimir
def imprimir_pdf(ruta_pdf, folio):
    if MODO_IMPRESION == "real":
        try:
            if sys.platform.startswith("win"):
                subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Start-Process -FilePath '%s' -Verb Print" % ruta_pdf],
                               timeout=60, check=False)
            elif sys.platform == "darwin":
                subprocess.run(["lp", ruta_pdf], timeout=60, check=False)
            else:
                subprocess.run(["lp", ruta_pdf], timeout=60, check=False)
            registrar("Trabajo enviado a la impresora predeterminada: %s" % folio)
        except Exception as e:  # noqa: BLE001
            registrar("No se pudo imprimir (%s); el PDF quedó en %s" % (e, ruta_pdf))
    else:
        registrar("MODO DEMO: documento guardado como saldría de la impresora: %s" % ruta_pdf)
        try:
            if sys.platform.startswith("win"):
                os.startfile(ruta_pdf)  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.run(["open", ruta_pdf], check=False)
            else:
                subprocess.run(["xdg-open", ruta_pdf], check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------- servidor
class Manejador(BaseHTTPRequestHandler):
    def _cabeceras(self, tipo="application/json"):
        self.send_header("Content-Type", tipo)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cabeceras()
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/estado"):
            cuerpo = json.dumps({"asistente": "Monografias", "estado": "activo",
                                 "version": "1.0", "modo": MODO_IMPRESION}).encode("utf-8")
            self.send_response(200)
            self._cabeceras()
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
        elif self.path in ("/", "/index.html"):
            html = ("<!DOCTYPE html><html lang='es'><meta charset='utf-8'>"
                    "<title>Asistente de Impresión</title>"
                    "<body style='font-family:sans-serif;text-align:center;padding:40px'>"
                    "<h1>🖨 Asistente de Impresión — ACTIVO</h1>"
                    "<p>Monografías en línea · puerto %d · modo %s</p>"
                    "<p>Ya puedes volver a la tienda e imprimir por el canal directo.</p>"
                    "</body></html>" % (PUERTO, MODO_IMPRESION)).encode("utf-8")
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
            paginas_b64 = datos.get("paginasBase64", [])
            if not paginas_b64:
                raise ValueError("El trabajo no trae páginas")
            paginas_rgb = [png_a_rgb(base64.b64decode(p)) for p in paginas_b64]
            pdf = construir_pdf(paginas_rgb, folio)
            os.makedirs(CARPETA_SALIDA, exist_ok=True)
            nombre = "impresion-%s.pdf" % folio.replace(" ", "_").replace(":", "").replace("/", "-")
            ruta = os.path.join(CARPETA_SALIDA, nombre)
            with open(ruta, "wb") as f:
                f.write(pdf)
            registrar("Trabajo recibido: %s (%d páginas, %d bytes)"
                      % (folio, len(paginas_rgb), len(pdf)))
            imprimir_pdf(ruta, folio)
            cuerpo = json.dumps({"ok": True, "folio": folio,
                                 "paginas": len(paginas_rgb)}).encode("utf-8")
            self.send_response(200)
            self._cabeceras()
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
        except Exception as e:  # noqa: BLE001
            registrar("ERROR en trabajo de impresión: %s" % e)
            cuerpo = json.dumps({"ok": False, "error": str(e)}).encode("utf-8")
            self.send_response(400)
            self._cabeceras()
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

    def log_message(self, _formato, *_args):
        pass  # silencio: el registro propio va a consola y al log


def main():
    os.makedirs(CARPETA_SALIDA, exist_ok=True)
    servidor = ThreadingHTTPServer(("127.0.0.1", PUERTO), Manejador)
    registrar("Asistente de Impresión iniciado en http://127.0.0.1:%d (modo %s)"
              % (PUERTO, MODO_IMPRESION))
    print("Deja esta ventana abierta mientras usas la tienda. Ctrl+C para salir.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nAsistente detenido.")


if __name__ == "__main__":
    main()
