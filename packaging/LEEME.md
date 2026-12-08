# Asistente de Impresión — ejecutable instalable

El asistente se distribuye como **instalador**, no como script: el suscriptor
descarga un solo archivo, lo instala con siguiente-siguiente, y el asistente
queda en su computadora (con opción de iniciar solo al encenderla y su
desinstalador, como cualquier programa).

## Qué se genera

| Plataforma | Artefacto | Cómo se genera |
|---|---|---|
| Windows | `AsistenteImpresion-Setup.exe` (instalador Inno Setup que coloca `AsistenteImpresion.exe`, accesos directos y desinstalador) | `build-windows.bat` o GitHub Actions |
| macOS | `AsistenteImpresion.app` | `build-macos.sh` o GitHub Actions |

El ejecutable se compila con **PyInstaller** (`--onefile --noconsole`) desde
`asistente-impresion.py`: un solo archivo, **sin necesidad de tener Python
instalado**, sin ventana de consola.

## Ruta recomendada: GitHub Actions (sin tocar ninguna PC)

El workflow `.github/workflows/instalador.yml` compila todo en máquinas de
GitHub (Windows y macOS) en cada push a `main`, y deja los instaladores como
artefactos descargables en la pestaña **Actions** del repositorio. Es la ruta
para generar el instalador de Windows aunque el desarrollo se haga en Mac/Linux
(PyInstaller **no** compila entre sistemas operativos: el .exe de Windows solo
sale de una máquina Windows real o virtual).

## Ruta local (Windows)

1. Instalar Python 3 e Inno Setup 6.
2. Doble clic a `packaging/build-windows.bat`.
3. El instalador queda en `packaging/salida/AsistenteImpresion-Setup.exe`.

## Notas de producción

- **Alojamiento del instalador**: Firebase Hosting en plan Spark **prohíbe
  archivos ejecutables** (.exe, .bat, .apk…), por eso la demo enlaza el `.py`.
  En producción el instalador se aloja en GitHub Releases, en el plan Blaze o
  en el hosting del cliente, y el panel de la tienda enlaza a ese archivo.
- **Firma de código**: sin firma, Windows SmartScreen muestra «Windows protegió
  su PC» la primera vez (se entra por «Más información → Ejecutar de todas
  formas»). Para quitar ese aviso se firma el instalador con un certificado de
  firma de código (OV/EV). En macOS, distribuir fuera de la App Store requiere
  firma + notarización con Apple Developer.
- El asistente compilado es el mismo programa probado en la demo: escucha en
  `http://127.0.0.1:18123`, recibe el trabajo y lo imprime limpio con su folio.
