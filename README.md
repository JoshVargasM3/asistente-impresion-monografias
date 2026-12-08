# Asistente de Impresión — Monografías en línea

Programa local que se instala en la computadora del suscriptor para que la
tienda de monografías le mande impresiones **limpias** directo a su impresora,
sin que el archivo pase por el navegador, sin diálogo de impresión y sin dejar
copia guardable.

Es el asistente real de la demo en vivo (https://fir-monografias.web.app):
escucha en `http://127.0.0.1:18123`, la página lo detecta con `GET /estado` y
le manda el trabajo con `POST /imprimir` (páginas en base64 + folio). En modo
`demo` guarda el PDF resultante en `~/Impresiones-Monografias/`; en modo
`real` lo manda a la impresora predeterminada (cambio de una línea en
`asistente-impresion.py`).

## Instalador (lo que descarga el suscriptor)

**No se distribuye el `.py`**: el suscriptor descarga un instalador y lo
instala con siguiente-siguiente, sin tener Python.

| Plataforma | Artefacto |
|---|---|
| Windows | `AsistenteImpresion-Setup.exe` (Inno Setup: instala `AsistenteImpresion.exe`, accesos directos, inicio con Windows opcional y desinstalador) |
| macOS | `AsistenteImpresion.app` |

## Cómo se compila (en la nube, sin tocar ninguna PC)

El workflow `.github/workflows/instalador.yml` compila todo en máquinas de
GitHub en cada push a `main`:

1. **Windows** (`windows-latest`): PyInstaller (`--onefile --noconsole`)
   genera `AsistenteImpresion.exe`, Inno Setup lo empaqueta en
   `AsistenteImpresion-Setup.exe` y queda como artefacto descargable en la
   pestaña **Actions**.
2. **macOS** (`macos-latest`): genera `AsistenteImpresion.app` como artefacto.
3. **Release**: al crear un tag `v1.0`, `v1.1`, etc., el instalador de Windows
   se publica como **Release** descargable (los artefactos de Actions caducan;
   el Release es el enlace estable para la tienda).

Para sacar la v1.0: `git tag v1.0 && git push origin v1.0`.

## Compilación local (opcional)

- Windows: doble clic a `packaging/build-windows.bat` (requiere Python 3 e
  Inno Setup 6). El instalador queda en `packaging/salida/`.
- macOS: `bash packaging/build-macos.sh`.

Detalle completo en `packaging/LEEME.md`.

## Notas para producción

- **Alojamiento**: Firebase Hosting en plan Spark prohíbe archivos
  ejecutables, por eso la demo enlaza el `.py`. En producción el instalador
  se aloja en los Releases de este repo (o en el hosting del cliente) y el
  panel de la tienda enlaza a ese archivo.
- **Firma de código**: sin firma, Windows SmartScreen muestra «Windows
  protegió su PC» la primera vez (se entra por «Más información → Ejecutar de
  todas formas»). Para quitar ese aviso se firma el instalador con un
  certificado de firma de código. En macOS, distribuir fuera de la App Store
  requiere firma + notarización con Apple Developer.
- **Seguridad**: el asistente solo escucha en `127.0.0.1` (esta computadora) y
  solo acepta trabajos con folio; no es un hueco para que cualquier página
  imprima en la máquina del suscriptor.
