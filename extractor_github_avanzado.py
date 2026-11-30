# -*- coding: utf-8 -*-
"""
extractor_github_avanzado.py — SUPER EXTRACTOR MULTI-REPOSITORIO (PESTAÑA 1)
- Soporta 4 niveles de profundidad, incluyendo el SUPER EXTRACTOR TOTAL (todo en 1 solo .TXT)
  y el Mapa Arquitectónico con firmas AST para pasar 11+ repositorios sin recortes.
- Soporta parámetros URL:
    ?repo=PROYECTOS-2026&auto=1                     -> Descarga 1 .TXT unificado
    ?repo=PROYECTOS-2026&parts=3&part=1&auto=1      -> Descarga Parte 1 de 3 (reparto equitativo por peso)
    ?repo=PROYECTOS-2026&parts=3&part=zip&auto=1    -> Descarga .ZIP con las 3 partes equitativas
    ?repo=ALL&modo=ast&auto=1                       -> Descarga portafolio completo en Mapa AST
- Captura repositorios públicos y privados (cuando Modo Admin está activo), Topics,
  visibilidad, archivo principal de entrada y archivos de configuración (.gitignore, .ipynb, etc.).
- Entrega tabla de peso/tokens por repositorio, botones directos por parte equitativa y 3 descargas base.
"""

import io
import os
import re
import ast
import json
import math
import base64
import zipfile
import urllib.parse
import urllib.request
from datetime import datetime

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components


HUB_PUBLIC_URL = "https://app-context-extractor-cl8x5kwfdodzvmx7m3vean.streamlit.app/"

EXTENSIONES_TEXTO = (
    ".py", ".md", ".txt", ".toml", ".json", ".yaml", ".yml",
    ".css", ".html", ".js", ".ts", ".rmd", ".r", ".sql", ".sh",
    ".csv", ".ipynb", ".ini", ".cfg"
)

EXTENSIONES_DATOS_PESADOS = (".csv", ".json", ".txt", ".html")

EXTENSIONES_MEDIA_BINARIAS = (
    ".webp", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg",
    ".mp4", ".mov", ".avi", ".mp3", ".wav",
    ".pdf", ".xlsx", ".xls", ".docx", ".doc", ".pptx", ".zip", ".rar",
)

PERFILES_KB_PARTE = {
    "360 KB — Universal (ChatGPT / Claude / Gemini)": 360,
    "900 KB — Gemini Pro / Neon Alto (1M)": 900,
    "1.250 KB — Ventana 1M (1 parte por chat)": 1250,
}

MAX_PARTES_EQUITATIVAS = 30

NOMBRES_CONFIG_ESPECIALES = {
    ".gitignore", "dockerfile", "procfile", "makefile",
    ".dockerignore", ".env.example", "license", "packages.txt"
}

MODOS_PROFUNDIDAD = [
    "SUPER EXTRACTOR TOTAL (Todo el código + docs en 1 solo .TXT)",
    "Código Limpio (Código completo, recorta .csv/.json/.txt pesados)",
    "Mapa Arquitectónico (11+ repos sin cortes: README + config + firmas AST)",
    "Solo Auditoría CMS (About + README + requirements + config)",
]

MAPA_ALIAS_MODO_URL = {
    "total": MODOS_PROFUNDIDAD[0],
    "full": MODOS_PROFUNDIDAD[0],
    "limpio": MODOS_PROFUNDIDAD[1],
    "clean": MODOS_PROFUNDIDAD[1],
    "ast": MODOS_PROFUNDIDAD[2],
    "mapa": MODOS_PROFUNDIDAD[2],
    "cms": MODOS_PROFUNDIDAD[3],
}

CATALOGO_COMPLEMENTARIO = {
    "mauriciovargas1516-ux": {
        "ramo": "Perfil GitHub y Portafolio Principal",
        "categoria": "Perfil y Portafolio",
        "sigla_archivo": "PERFIL_PORTAFOLIO_GITHUB",
        "corto": "PERFIL",
        "docente": "Portafolio Técnico Profesional",
        "app_url": "https://github.com/mauriciovargas1516-ux",
        "descripcion": "README de perfil principal y presentación del portafolio técnico en GitHub.",
        "topics": ["portfolio", "python", "streamlit", "chile"],
    },
    "insumaes-woocommerce-automation": {
        "ramo": "Insumaes — Automatización WooCommerce e Inventario",
        "categoria": "Proyecto Comercial / Automatización",
        "sigla_archivo": "INSUMAES_WOOCOMMERCE",
        "corto": "INSUMAES",
        "docente": "Operación Comercial E-Commerce",
        "app_url": "",
        "descripcion": "Automatización de inventario, sincronización de catálogo y operaciones omnicanal en WooCommerce.",
        "topics": ["python", "woocommerce", "automation", "ecommerce", "inventory"],
    },
    "motor-planos-sec-te1-chile": {
        "ramo": "Motor Planos Eléctricos SEC TE1 Chile",
        "categoria": "Ingeniería y Automatización",
        "sigla_archivo": "MOTOR_PLANOS_SEC_TE1",
        "corto": "SEC_TE1",
        "docente": "Instalaciones Eléctricas Chile",
        "app_url": "",
        "descripcion": "Automatización de cuadros de carga, cálculos normativos y documentación técnica para declaraciones SEC TE1.",
        "topics": ["python", "sec-chile", "te1", "electrical-engineering", "automation"],
    },
    "motor-auditor-dte-finops": {
        "ramo": "Motor Auditor DTE y FinOps",
        "categoria": "FinOps y Tributario",
        "sigla_archivo": "MOTOR_AUDITOR_DTE_FINOPS",
        "corto": "AUDITOR_DTE",
        "docente": "Auditoría Tributaria y Cloud",
        "app_url": "",
        "descripcion": "Motor de auditoría de Documentos Tributarios Electrónicos (DTE SII) y control financiero operativo.",
        "topics": ["python", "sii-chile", "dte", "finops", "audit"],
    },
    "motor-conciliador-chile": {
        "ramo": "Motor Conciliador Financiero Chile",
        "categoria": "Finanzas y Conciliación",
        "sigla_archivo": "MOTOR_CONCILIADOR_CHILE",
        "corto": "CONCILIADOR",
        "docente": "Conciliación Bancaria y Facturación",
        "app_url": "",
        "descripcion": "Cruce y conciliación automatizada de cartolas bancarias, pagos y documentos tributarios en Chile.",
        "topics": ["python", "fintech", "reconciliation", "chile", "pandas"],
    },
}


# ==============================================================================
# 1. UTILIDADES DE METADATOS, API GITHUB Y PARSEO DE ARCHIVOS
# ==============================================================================

def _obtener_meta_extendida(nombre_repo, mapa_repos, usuario_gh, desc_api="", homepage_api=""):
    if nombre_repo in mapa_repos:
        base = dict(mapa_repos[nombre_repo])
        base.setdefault("categoria", "Cátedra ULagos 2026")
        return base
    if nombre_repo in CATALOGO_COMPLEMENTARIO:
        base = dict(CATALOGO_COMPLEMENTARIO[nombre_repo])
        base.setdefault("repo_url", f"https://github.com/{usuario_gh}/{nombre_repo}")
        return base

    limpio = re.sub(r"[^A-Za-z0-9]+", "_", nombre_repo).strip("_").upper()
    return {
        "ramo": nombre_repo,
        "categoria": "Otros Proyectos",
        "sigla_archivo": limpio,
        "corto": limpio[:12],
        "docente": "Desarrollo Independiente",
        "app_url": homepage_api or "",
        "repo_url": f"https://github.com/{usuario_gh}/{nombre_repo}",
        "descripcion": desc_api or "Repositorio de código en GitHub.",
        "topics": [],
    }


def _gh_get_json(url, token=""):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ULagos-Super-Extractor-2026",
    }
    if token and token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


@st.cache_data(ttl=180, show_spinner=False)
def listar_repos_completo(usuario, token="", mapa_repos_keys=()):
    """Lista repositorios con Topics, visibilidad y rama; incluye privados si hay token."""
    datos = []
    usando_fallback = False

    if token and token.strip():
        try:
            bruto = _gh_get_json(
                "https://api.github.com/user/repos?per_page=100&sort=updated&affiliation=owner",
                token=token,
            )
            datos = [
                d for d in bruto
                if d.get("owner", {}).get("login", "").lower() == usuario.lower()
            ]
        except Exception:
            datos = []

    if not datos:
        try:
            datos = _gh_get_json(
                f"https://api.github.com/users/{urllib.parse.quote(usuario)}/repos?per_page=100&sort=updated",
                token=token,
            )
        except Exception:
            usando_fallback = True
            nombres_vistos = []
            try:
                req = urllib.request.Request(
                    f"https://github.com/{usuario}?tab=repositories",
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    html_txt = resp.read().decode("utf-8", errors="replace")
                patron = rf'href="/{re.escape(usuario)}/([^/"?#]+)"[^>]*itemprop="name codeRepository"'
                for m in re.finditer(patron, html_txt):
                    r_n = m.group(1).strip()
                    if r_n and r_n not in nombres_vistos:
                        nombres_vistos.append(r_n)
            except Exception:
                pass
            for k in list(mapa_repos_keys) + list(CATALOGO_COMPLEMENTARIO.keys()):
                if k not in nombres_vistos:
                    nombres_vistos.append(k)
            return [
                {
                    "name": rn,
                    "description": "",
                    "html_url": f"https://github.com/{usuario}/{rn}",
                    "homepage": "",
                    "topics": [],
                    "private": False,
                    "default_branch": "main",
                    "updated_at": datetime.now().strftime("%Y-%m-%d"),
                    "language": "",
                }
                for rn in nombres_vistos
            ], True

    repos = []
    for d in datos:
        repos.append({
            "name": d.get("name", ""),
            "description": d.get("description") or "",
            "html_url": d.get("html_url", ""),
            "homepage": d.get("homepage") or "",
            "topics": d.get("topics") or [],
            "private": bool(d.get("private", False)),
            "default_branch": d.get("default_branch", "main"),
            "updated_at": (d.get("updated_at") or "")[:10],
            "language": d.get("language") or "",
        })
    return repos, usando_fallback


def _descargar_zip_codeload(usuario, nombre_repo, rama_preferida="main", token=""):
    ramas = []
    for r in [rama_preferida, "main", "master"]:
        if r and r not in ramas:
            ramas.append(r)

    ultimo_error = None
    for rama in ramas:
        url_zip = f"https://codeload.github.com/{usuario}/{nombre_repo}/zip/refs/heads/{rama}"
        headers = {"User-Agent": "Mozilla/5.0"}
        if token and token.strip():
            headers["Authorization"] = f"Bearer {token.strip()}"
        req = urllib.request.Request(url_zip, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except Exception as exc:
            ultimo_error = exc
    raise RuntimeError(f"No se pudo descargar ZIP de {nombre_repo}: {ultimo_error}")


def _es_archivo_extraible(ruta_rel):
    base = os.path.basename(ruta_rel).lower()
    if base in NOMBRES_CONFIG_ESPECIALES:
        return True
    return base.endswith(EXTENSIONES_TEXTO)


def _limpiar_notebook_ipynb(texto_json):
    """Convierte un .ipynb a texto legible conservando solo celdas markdown y código (sin imágenes base64)."""
    try:
        nb = json.loads(texto_json)
        salidas = []
        for idx, celda in enumerate(nb.get("cells", []), start=1):
            tipo = celda.get("cell_type", "code").upper()
            fuente = "".join(celda.get("source", []))
            if fuente.strip():
                salidas.append(f"# --- CELDA {idx} [{tipo}] ---\n{fuente}")
        return "\n\n".join(salidas) if salidas else "[Notebook sin celdas de texto/código]"
    except Exception:
        return texto_json


_RE_DATA_URI_B64 = re.compile(
    r"(data:(?:image|font|audio|video|application)/[a-zA-Z0-9.+_-]+;base64,)([A-Za-z0-9+/=\r\n]{200,})",
    re.IGNORECASE,
)

_RE_HTML_CONST_PESADA = re.compile(
    r"""((?:const|let|var)\s+[A-Za-z0-9_]+\s*=\s*)("(?:[^"\\]|\\.){30000,}"|'(?:[^'\\]|\\.){30000,}')""",
    re.DOTALL,
)


def _limpiar_base64_y_ruido_ia(texto: str, ruta_low: str):
    """
    Elimina bloques Base64 embebidos (ej. certificados PNG/JPG dentro de HTML)
    y snapshots HTML gigantes dentro de variables JS en archivos .html para evitar
    que quemen ventana de contexto y recorten los scripts .py en chats de IA.
    """
    bytes_ahorrados = 0

    def _reemp_b64(m):
        nonlocal bytes_ahorrados
        cab = m.group(1)
        carga = m.group(2)
        kb = len(carga) / 1024.0
        bytes_ahorrados += len(carga)
        return f"{cab}[BASE64_OMITIDO_~{kb:.1f}_KB]"

    limpio = _RE_DATA_URI_B64.sub(_reemp_b64, texto)

    if ruta_low.endswith(".html"):
        def _reemp_const_html(m):
            nonlocal bytes_ahorrados
            pref = m.group(1)
            val = m.group(2)
            kb = len(val) / 1024.0
            bytes_ahorrados += len(val)
            return f'{pref}"[SNAPSHOT_HTML_EMBEBIDO_OMITIDO_~{kb:.1f}_KB]"'

        limpio = _RE_HTML_CONST_PESADA.sub(_reemp_const_html, limpio)

    return limpio, bytes_ahorrados


def _construir_inventario_compacto(archivos_zip: list, entrypoint: str, agrupar_multimedia: bool = True) -> list:
    """
    Genera el inventario de archivos. Si una subcarpeta tiene más de 15 archivos
    multimedia/binarios (ej. fotos/*.webp), los agrupa en 1 sola línea resumen
    para no repetir cientos de líneas idénticas en cada parte .TXT.
    """
    lineas = [f"#### INVENTARIO DE ARCHIVOS ({len(archivos_zip)} archivos | Entrypoint: {entrypoint}):"]
    if not agrupar_multimedia:
        for ruta_rel, zinfo in archivos_zip:
            lineas.append(f"  - {ruta_rel} ({zinfo.file_size:,} bytes)")
        lineas.append("")
        return lineas

    por_carpeta_bin = {}
    for ruta_rel, zinfo in archivos_zip:
        carp = os.path.dirname(ruta_rel)
        ext_f = os.path.splitext(ruta_rel)[1].lower()
        if carp and ext_f in EXTENSIONES_MEDIA_BINARIAS:
            por_carpeta_bin.setdefault(carp, []).append((ruta_rel, zinfo, ext_f))

    carpetas_agrupadas = {c for c, lst in por_carpeta_bin.items() if len(lst) > 15}
    carpetas_emitidas = set()

    for ruta_rel, zinfo in archivos_zip:
        carp = os.path.dirname(ruta_rel)
        ext_f = os.path.splitext(ruta_rel)[1].lower()
        if carp in carpetas_agrupadas and ext_f in EXTENSIONES_MEDIA_BINARIAS:
            if carp not in carpetas_emitidas:
                lst = por_carpeta_bin[carp]
                total_mb = sum(zi.file_size for _, zi, _ in lst) / (1024.0 * 1024.0)
                exts_str = ", ".join(sorted({e for _, _, e in lst}))
                lineas.append(
                    f"  - {carp}/ [{len(lst)} archivos multimedia/binarios agrupados ({exts_str}) | {total_mb:,.1f} MB]"
                )
                carpetas_emitidas.add(carp)
            continue
        lineas.append(f"  - {ruta_rel} ({zinfo.file_size:,} bytes)")

    lineas.append("")
    return lineas


def _extraer_firmas_ast_python(codigo_py):
    """Extrae imports, clases, funciones y sus docstrings de un archivo .py para el Modo Mapa."""
    try:
        arbol = ast.parse(codigo_py)
    except Exception:
        lineas = [
            l for l in codigo_py.splitlines()
            if l.lstrip().startswith(("def ", "class ", "import ", "from "))
        ]
        return "\n".join(lineas[:80]) if lineas else "[Sin definiciones detectadas]"

    resumen = []
    imports = []
    for nodo in arbol.body:
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                imports.append(alias.name)
        elif isinstance(nodo, ast.ImportFrom):
            mod = nodo.module or ""
            imports.append(mod)

    if imports:
        unicos = sorted(set(i for i in imports if i))
        resumen.append(f"Imports ({len(unicos)}): {', '.join(unicos)}")

    doc_mod = ast.get_docstring(arbol)
    if doc_mod:
        primera_lin = doc_mod.strip().splitlines()[0][:160]
        resumen.append(f"Docstring: {primera_lin}")

    for nodo in arbol.body:
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = [a.arg for a in nodo.args.args]
            resumen.append(f"def {nodo.name}({', '.join(args)})  [línea {nodo.lineno}]")
        elif isinstance(nodo, ast.ClassDef):
            metodos = [
                f"{n.name}()"
                for n in nodo.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            resumen.append(f"class {nodo.name} [línea {nodo.lineno}] -> métodos: {', '.join(metodos[:15])}")

    return "\n".join(resumen) if resumen else "[Script procedural sin funciones/clases top-level]"


def _detectar_entrypoint(rutas_archivos):
    bajas = {r.lower(): r for r in rutas_archivos}
    for cand in ["app.py", "consola_web.py", "main.py", "streamlit_app.py", "index.py"]:
        if cand in bajas:
            return bajas[cand]
    pys = [r for r in rutas_archivos if r.lower().endswith(".py")]
    return pys[0] if pys else "-"


# ==============================================================================
# 2. EXTRACTOR DE REPOSITORIO POR NIVEL DE PROFUNDIDAD + REPARTO EQUITATIVO
# ==============================================================================

def extraer_repo_segun_modo(
    usuario,
    repo_info,
    mapa_repos,
    modo_profundidad,
    token="",
    incluir_literatura=True,
    fn_formatear_cuadrilla=None,
    limpiar_ruido_ia=True,
):
    nombre_repo = repo_info["name"]
    rama = repo_info.get("default_branch", "main")
    meta = _obtener_meta_extendida(
        nombre_repo, mapa_repos, usuario,
        repo_info.get("description", ""), repo_info.get("homepage", "")
    )
    topics = repo_info.get("topics") or meta.get("topics") or []
    visibilidad = "Privado" if repo_info.get("private") else "Público"
    homepage = repo_info.get("homepage") or meta.get("app_url") or "No especificada"

    cabecera_meta = [
        f"### REPOSITORIO: {nombre_repo} | {meta['ramo']}",
        f"Categoría: {meta.get('categoria', '-')} | Visibilidad: {visibilidad} | Rama: {rama} | Última actualización: {repo_info.get('updated_at', '-')}",
        f"Contexto / Docente: {meta['docente']}",
        f"About (Descripción): {repo_info.get('description') or meta['descripcion']}",
        f"Topics: {', '.join(topics) if topics else '(sin topics)'}",
        f"URL GitHub: {repo_info.get('html_url') or meta['repo_url']}",
        f"App / Homepage: {homepage}",
        "-" * 92,
    ]

    lit_txt = ""
    if incluir_literatura and callable(fn_formatear_cuadrilla):
        lit_txt = fn_formatear_cuadrilla(meta["ramo"]) or ""

    inventario_lines = []
    unidades_archivo = []
    archivos_incluidos = 0
    entrypoint = "-"
    aviso_zip = ""

    try:
        zip_bytes = _descargar_zip_codeload(usuario, nombre_repo, rama_preferida=rama, token=token)
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            archivos_zip = []
            for zinfo in zf.infolist():
                if zinfo.is_dir():
                    continue
                partes = zinfo.filename.split("/", 1)
                ruta_rel = partes[1] if len(partes) > 1 else zinfo.filename
                if ruta_rel:
                    archivos_zip.append((ruta_rel, zinfo))

            archivos_zip.sort(key=lambda x: x[0])
            rutas_todas = [r for r, _ in archivos_zip]
            entrypoint = _detectar_entrypoint(rutas_todas)

            inventario_lines.extend(
                _construir_inventario_compacto(
                    archivos_zip, entrypoint, agrupar_multimedia=limpiar_ruido_ia
                )
            )

            for ruta_rel, zinfo in archivos_zip:
                if not _es_archivo_extraible(ruta_rel):
                    continue

                base_low = os.path.basename(ruta_rel).lower()
                ruta_low = ruta_rel.lower()
                es_meta_core = base_low in (
                    "readme.md", "requirements.txt", "packages.txt", "config.toml", ".gitignore"
                )

                if modo_profundidad == "Solo Auditoría CMS (About + README + requirements + config)":
                    if not es_meta_core:
                        continue

                try:
                    raw_bytes = zf.read(zinfo)
                    texto = raw_bytes.decode("utf-8", errors="replace")
                except Exception as exc:
                    bloque_err = f"#### ARCHIVO: {nombre_repo}/{ruta_rel}\n[No decodificable: {exc}]\n\n"
                    unidades_archivo.append({
                        "repo": nombre_repo,
                        "ruta": f"{nombre_repo}/{ruta_rel}",
                        "texto": bloque_err,
                        "bytes": len(bloque_err.encode("utf-8")),
                    })
                    continue

                if ruta_low.endswith(".ipynb"):
                    texto = _limpiar_notebook_ipynb(texto)

                if limpiar_ruido_ia:
                    texto, _ = _limpiar_base64_y_ruido_ia(texto, ruta_low)

                bloque_txt = None

                if modo_profundidad == "Mapa Arquitectónico (11+ repos sin cortes: README + config + firmas AST)":
                    if ruta_low.endswith(".py"):
                        bloque_txt = (
                            f"#### FIRMAS PYTHON (AST): {nombre_repo}/{ruta_rel} ({zinfo.file_size:,} bytes)\n"
                            + "-" * 70 + "\n"
                            + _extraer_firmas_ast_python(texto) + "\n\n"
                        )
                    elif es_meta_core or ruta_low.endswith((".toml", ".yml", ".yaml", ".sql")):
                        bloque_txt = (
                            f"#### ARCHIVO: {nombre_repo}/{ruta_rel}\n"
                            + "-" * 70 + "\n"
                            + texto + "\n\n"
                        )
                    else:
                        continue

                elif modo_profundidad == "Código Limpio (Código completo, recorta .csv/.json/.txt pesados)":
                    limite_bytes = 40000 if ruta_low.endswith(".html") else 15000
                    if (
                        ruta_low.endswith(EXTENSIONES_DATOS_PESADOS)
                        and base_low not in ("requirements.txt", "packages.txt")
                        and len(texto.encode("utf-8")) > limite_bytes
                    ):
                        lineas = texto.splitlines()
                        n_muestra = 60 if ruta_low.endswith(".html") else 40
                        muestra = "\n".join(lineas[:n_muestra])
                        bloque_txt = (
                            f"#### ARCHIVO (MUESTRA {min(n_muestra, len(lineas))}/{len(lineas)} líneas): {nombre_repo}/{ruta_rel} ({zinfo.file_size:,} bytes originales)\n"
                            + "-" * 70 + "\n"
                            + muestra
                            + f"\n\n[... {max(0, len(lineas) - n_muestra)} líneas adicionales omitidas en Modo Código Limpio ...]\n\n"
                        )

                if bloque_txt is None:
                    bloque_txt = (
                        f"#### ARCHIVO: {nombre_repo}/{ruta_rel}\n"
                        + "-" * 70 + "\n"
                        + texto + "\n\n"
                    )

                unidades_archivo.append({
                    "repo": nombre_repo,
                    "ruta": f"{nombre_repo}/{ruta_rel}",
                    "texto": bloque_txt,
                    "bytes": len(bloque_txt.encode("utf-8")),
                })
                archivos_incluidos += 1

    except Exception as exc_zip:
        aviso_zip = f"[Aviso al extraer {nombre_repo}: {exc_zip}]\n"

    cabecera_compacta = "\n".join(cabecera_meta + inventario_lines)
    partes_full = list(cabecera_meta)
    if lit_txt:
        partes_full.append(lit_txt)
    partes_full.extend(inventario_lines)
    if aviso_zip:
        partes_full.append(aviso_zip)
    partes_full.extend(u["texto"] for u in unidades_archivo)

    texto_repo = "\n".join(partes_full)
    stats = {
        "Repositorio": nombre_repo,
        "Categoría": meta.get("categoria", "-"),
        "Visibilidad": visibilidad,
        "Entrypoint": entrypoint,
        "Archivos Extraídos": archivos_incluidos,
        "Tamaño (KB)": round(len(texto_repo.encode("utf-8")) / 1024.0, 1),
        "Tokens Est.": int(len(texto_repo) / 4),
    }
    meta_pack = {
        "repo": nombre_repo,
        "cabecera_compacta": cabecera_compacta,
        "cuadrilla": lit_txt,
        "aviso_zip": aviso_zip,
    }
    return texto_repo, stats, unidades_archivo, meta_pack


def _dividir_unidad_por_lineas(unidad: dict, n_trozos: int) -> list:
    """Respaldo cuando hay menos archivos que partes solicitadas: parte el archivo más grande por líneas."""
    lineas = unidad["texto"].splitlines(keepends=True)
    if len(lineas) <= 1 or n_trozos <= 1:
        return [unidad]
    total_b = sum(len(l.encode("utf-8")) for l in lineas)
    objetivo = max(1, total_b // n_trozos)
    resultado = []
    acum = []
    b_acum = 0
    idx_sub = 1
    for lin in lineas:
        lb = len(lin.encode("utf-8"))
        if acum and b_acum + lb > objetivo and len(resultado) < n_trozos - 1:
            txt_s = "".join(acum)
            if idx_sub > 1:
                txt_s = f"#### CONTINUACIÓN ({idx_sub}/{n_trozos}): {unidad['ruta']}\n" + "-" * 70 + "\n" + txt_s
            resultado.append({
                "repo": unidad["repo"],
                "ruta": f"{unidad['ruta']} [parte {idx_sub}/{n_trozos}]",
                "texto": txt_s,
                "bytes": len(txt_s.encode("utf-8")),
            })
            idx_sub += 1
            acum = [lin]
            b_acum = lb
        else:
            acum.append(lin)
            b_acum += lb
    if acum:
        txt_s = "".join(acum)
        if idx_sub > 1:
            txt_s = f"#### CONTINUACIÓN ({idx_sub}/{n_trozos}): {unidad['ruta']}\n" + "-" * 70 + "\n" + txt_s
        resultado.append({
            "repo": unidad["repo"],
            "ruta": f"{unidad['ruta']} [parte {idx_sub}/{n_trozos}]",
            "texto": txt_s,
            "bytes": len(txt_s.encode("utf-8")),
        })
    return resultado


def construir_partes_equitativas(
    unidades_totales: list,
    meta_packs: list,
    encabezado_global: str,
    fecha_hoy: str,
    num_partes: int,
) -> list:
    """
    Reparte los archivos equitativamente en `num_partes` archivos .TXT por peso real en bytes
    (algoritmo greedy bin-packing), evitando cortar archivos .py por la mitad siempre que sea posible.
    Retorna lista de dicts: [{"parte", "total", "kb", "n_archivos", "archivos", "bytes", "texto"}]
    """
    num_partes = max(1, min(int(num_partes), MAX_PARTES_EQUITATIVAS))
    trabajo = list(unidades_totales)

    # Si hay menos archivos que partes pedidas, subdividir el archivo más pesado para no dejar partes vacías
    while len(trabajo) < num_partes and trabajo:
        idx_max = max(range(len(trabajo)), key=lambda i: trabajo[i]["bytes"])
        objetivo_sub = max(2, num_partes - len(trabajo) + 1)
        trozos = _dividir_unidad_por_lineas(trabajo[idx_max], objetivo_sub)
        if len(trozos) <= 1:
            break
        trabajo.pop(idx_max)
        trabajo.extend(trozos)

    cubetas = [[] for _ in range(num_partes)]
    pesos = [0] * num_partes

    for u in sorted(trabajo, key=lambda x: x["bytes"], reverse=True):
        idx_menor = pesos.index(min(pesos))
        cubetas[idx_menor].append(u)
        pesos[idx_menor] += u["bytes"]

    for c in cubetas:
        c.sort(key=lambda x: (x["repo"].lower(), x["ruta"].lower()))

    # Mapa global de distribución para que cada parte sepa dónde quedó cada archivo
    resumen_mapa = ["MAPA DE REPARTO EQUITATIVO POR PESO:"]
    for i_c, c in enumerate(cubetas, start=1):
        kb_c = pesos[i_c - 1] / 1024.0
        nombres_c = ", ".join(os.path.basename(x["ruta"]) for x in c)
        resumen_mapa.append(f"  * Parte {i_c}/{num_partes} (~{kb_c:.1f} KB | {len(c)} archivos): {nombres_c}")
    bloque_mapa = "\n".join(resumen_mapa) + "\n" + "=" * 94 + "\n\n"

    cabeceras_compactas = "\n".join(mp["cabecera_compacta"] for mp in meta_packs)
    cuadrillas_p1 = "\n".join(mp["cuadrilla"] for mp in meta_packs if mp.get("cuadrilla"))

    partes_finales = []
    for i_p, cubeta in enumerate(cubetas, start=1):
        cab_parte = (
            "=" * 94 + "\n"
            f"PARTE {i_p} DE {num_partes} (REPARTO EQUITATIVO) | FECHA: {fecha_hoy} | "
            f"ARCHIVOS EN ESTA PARTE: {len(cubeta)} DE {len(trabajo)}\n"
            + "=" * 94 + "\n"
            + encabezado_global
            + bloque_mapa
            + cabeceras_compactas + "\n"
        )
        if i_p == 1 and cuadrillas_p1:
            cab_parte += cuadrillas_p1 + "\n"

        cuerpo_parte = "".join(u["texto"] for u in cubeta)
        texto_final = cab_parte + cuerpo_parte
        raw_b = texto_final.encode("utf-8")
        partes_finales.append({
            "parte": i_p,
            "total": num_partes,
            "kb": round(len(raw_b) / 1024.0, 1),
            "n_archivos": len(cubeta),
            "archivos": [u["ruta"] for u in cubeta],
            "texto": texto_final,
            "bytes": raw_b,
        })

    return partes_finales


def _crear_zip_por_repo(bloques_por_repo, encabezado_global, fecha_hoy):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"00_INDICE_MAESTRO_{fecha_hoy}.txt", encabezado_global.encode("utf-8"))
        for idx, (r_nom, contenido) in enumerate(bloques_por_repo, start=1):
            zf.writestr(f"{idx:02d}_{r_nom}_{fecha_hoy}.txt", contenido.encode("utf-8"))
    return buf.getvalue()


def _crear_zip_de_partes(partes_lista: list, base_nombre: str, fecha_hoy: str) -> bytes:
    buf = io.BytesIO()
    total_p = len(partes_lista)
    prefijo = re.sub(r"\.txt$", "", base_nombre, flags=re.IGNORECASE)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in partes_lista:
            nom_f = f"{prefijo}_PARTE_{p['parte']}_DE_{total_p}.txt"
            zf.writestr(nom_f, p["bytes"])
    return buf.getvalue()


def _disparar_descarga_automatica_js(
    bytes_archivo: bytes,
    nombre_archivo: str,
    mime_type: str = "text/plain;charset=utf-8",
):
    """Dispara automáticamente la descarga en el navegador cuando se entra con ?repo=...&auto=1."""
    b64 = base64.b64encode(bytes_archivo).decode("ascii")
    nombre_seguro = re.sub(r"[^A-Za-z0-9_.-]+", "_", nombre_archivo)
    html_dl = f"""
    <!DOCTYPE html>
    <html>
    <body>
    <script>
    (function() {{
        try {{
            const b64Data = "{b64}";
            const byteCharacters = atob(b64Data);
            const byteNumbers = new Array(byteCharacters.length);
            for (let i = 0; i < byteCharacters.length; i++) {{
                byteNumbers[i] = byteCharacters.charCodeAt(i);
            }}
            const byteArray = new Uint8Array(byteNumbers);
            const blob = new Blob([byteArray], {{ type: "{mime_type}" }});
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.style.display = "none";
            a.href = url;
            a.download = "{nombre_seguro}";
            document.body.appendChild(a);
            a.click();
            setTimeout(function() {{
                URL.revokeObjectURL(url);
                document.body.removeChild(a);
            }}, 4000);
        }} catch (e) {{
            console.error("Auto-download error:", e);
        }}
    }})();
    </script>
    </body>
    </html>
    """
    components.html(html_dl, height=0, width=0)


def _nombre_archivo_parte(nombre_base_txt: str, parte: int, total_partes: int) -> str:
    raiz = re.sub(r"\.txt$", "", nombre_base_txt, flags=re.IGNORECASE)
    return f"{raiz}_P{parte}de{total_partes}.txt"


# ==============================================================================
# 3. INTERFAZ DE LA PESTAÑA 1 (SUPER EXTRACTOR GITHUB)
# ==============================================================================

def renderizar_extractor_github(
    usuario_gh,
    token_gh,
    mapa_repos,
    incluir_lit_en_txt=True,
    fn_formatear_cuadrilla=None,
    fn_cargar_boveda=None,
):
    st.markdown(
        "<div class='sec-header'>1. SUPER EXTRACTOR GITHUB — TODO EN 1 .TXT, REPARTO EQUITATIVO EN PARTES Y MAPA AST</div>",
        unsafe_allow_html=True,
    )

    lista_repos, usando_fallback = listar_repos_completo(
        usuario_gh, token=token_gh, mapa_repos_keys=tuple(mapa_repos.keys())
    )
    mapa_objetos = {r["name"]: r for r in lista_repos}
    nombres_disp = list(mapa_objetos.keys())

    if usando_fallback:
        st.caption("Modo directo Codeload activo (sin consumir cuota de GitHub API).")
    elif token_gh and token_gh.strip():
        n_priv = sum(1 for r in lista_repos if r.get("private"))
        st.caption(f"Conectado con Token Admin: {len(lista_repos)} repositorios detectados ({n_priv} privados incluidos).")

    if not nombres_disp:
        st.warning("No se encontraron repositorios para este usuario.")
        return

    # --------------------------------------------------------------------------
    # LECTURA DE PARÁMETROS URL (?repo=...&parts=3&part=1&modo=total&auto=1)
    # --------------------------------------------------------------------------
    repo_param_raw = str(st.query_params.get("repo", "")).strip()
    auto_param_raw = str(st.query_params.get("auto", "")).strip().lower()
    parts_param_raw = str(st.query_params.get("parts", "")).strip()
    part_param_raw = str(st.query_params.get("part", "")).strip().lower()
    modo_param_raw = str(st.query_params.get("modo", "")).strip().lower()

    try:
        parts_desde_url = max(1, min(int(parts_param_raw), MAX_PARTES_EQUITATIVAS)) if parts_param_raw else 1
    except ValueError:
        parts_desde_url = 1

    part_es_zip = (part_param_raw == "zip") or (parts_desde_url > 1 and not part_param_raw)
    try:
        part_desde_url = max(1, min(int(part_param_raw), parts_desde_url)) if (part_param_raw and not part_es_zip) else 1
    except ValueError:
        part_desde_url = 1

    es_all_url = repo_param_raw.upper() == "ALL"
    mapa_lower_nombres = {n.lower(): n for n in nombres_disp}
    repo_desde_url = None
    if repo_param_raw and not es_all_url:
        if repo_param_raw.lower() in mapa_lower_nombres:
            repo_desde_url = mapa_lower_nombres[repo_param_raw.lower()]
        elif repo_param_raw in mapa_repos or repo_param_raw in CATALOGO_COMPLEMENTARIO:
            repo_desde_url = repo_param_raw
            if repo_desde_url not in mapa_objetos:
                mapa_objetos[repo_desde_url] = {"name": repo_desde_url, "default_branch": "main"}
                nombres_disp.append(repo_desde_url)

    opciones_modo_sel = [
        "Portafolio Completo (Todos los repos)",
        "Por Repositorio / Asignatura Específica",
        "Selección Manual Múltiple",
    ]

    firma_url_ui = f"{repo_param_raw}|{modo_param_raw}|{parts_desde_url}|{part_param_raw}"
    if (repo_desde_url or es_all_url) and st.session_state.get("ext_last_url_sig") != firma_url_ui:
        st.session_state["ext_modo_sel"] = (
            "Portafolio Completo (Todos los repos)"
            if es_all_url
            else "Por Repositorio / Asignatura Específica"
        )
        if modo_param_raw in MAPA_ALIAS_MODO_URL:
            st.session_state["ext_modo_prof"] = MAPA_ALIAS_MODO_URL[modo_param_raw]
        st.session_state["ext_last_url_sig"] = firma_url_ui

    c_mod, c_prof = st.columns([1.4, 2.6])
    with c_mod:
        modo_seleccion = st.radio(
            "1. Qué repositorios empaquetar:",
            options=opciones_modo_sel,
            key="ext_modo_sel",
        )

    with c_prof:
        modo_profundidad = st.selectbox(
            "2. Nivel de captura y profundidad:",
            options=MODOS_PROFUNDIDAD,
            key="ext_modo_prof",
        )

        if modo_seleccion == "Portafolio Completo (Todos los repos)":
            repos_seleccionados = nombres_disp
            st.caption(f"Se procesarán los {len(repos_seleccionados)} repositorios de `{usuario_gh}`.")
        elif modo_seleccion == "Por Repositorio / Asignatura Específica":
            opciones_etq = []
            idx_default_one = 0
            for idx_r, rn in enumerate(nombres_disp):
                m = _obtener_meta_extendida(rn, mapa_repos, usuario_gh)
                etq_r = f"[{m.get('categoria', 'Repo')}] {rn} — {m['ramo']}"
                opciones_etq.append(etq_r)
                if repo_desde_url and rn == repo_desde_url:
                    idx_default_one = idx_r
            elegido = st.selectbox(
                "Selecciona el repositorio:",
                options=opciones_etq,
                index=idx_default_one,
                key="ext_one_sel",
            )
            clave_r = elegido.split("] ", 1)[1].split(" — ", 1)[0].strip()
            repos_seleccionados = [clave_r] if clave_r in mapa_objetos else [nombres_disp[0]]
        else:
            def_sel = [r for r in ["PROYECTOS-2026", "DESARROLLO-Y-GESTION-TERRITORIAL-2026"] if r in nombres_disp] or nombres_disp[:1]
            repos_seleccionados = st.multiselect(
                "Elige los repositorios a incluir:",
                options=nombres_disp,
                default=def_sel,
                key="ext_multi_sel",
            )

    c_opt1, c_opt2 = st.columns([1.8, 2.2])
    with c_opt1:
        limpiar_ruido_ia = st.checkbox(
            "Limpiar Base64, snapshots HTML masivos e inventarios de fotos (ahorra tokens y evita recortes)",
            value=True,
            key="ext_limpiar_b64",
        )
    with c_opt2:
        perfil_kb_sel = st.selectbox(
            "Peso objetivo por parte (auto-calcula cuántas partes generar al compilar):",
            options=list(PERFILES_KB_PARTE.keys()),
            index=0,
            key="ext_kb_perfil_top",
        )
    kb_objetivo_actual = PERFILES_KB_PARTE.get(perfil_kb_sel, 360)

    incluir_boveda_moodle = False
    if callable(fn_cargar_boveda):
        incluir_boveda_moodle = st.checkbox(
            "Modo Mega-Contexto: anexar también la Bóveda Moodle destilada (.txt del servidor) al final del Super .TXT",
            value=False,
            key="ext_inc_boveda",
        )

    fecha_hoy = datetime.now().strftime("%Y-%m-%d")
    tag_modo = {
        MODOS_PROFUNDIDAD[0]: "SUPER_TOTAL",
        MODOS_PROFUNDIDAD[1]: "CODIGO_LIMPIO",
        MODOS_PROFUNDIDAD[2]: "MAPA_ARQUITECTURA",
        MODOS_PROFUNDIDAD[3]: "AUDITORIA_CMS",
    }[modo_profundidad]

    if len(repos_seleccionados) == len(nombres_disp) and len(repos_seleccionados) > 1:
        nombre_sugerido = f"CONTEXTO_PORTAFOLIO_{tag_modo}_{fecha_hoy}.txt"
    elif len(repos_seleccionados) == 1:
        m0 = _obtener_meta_extendida(repos_seleccionados[0], mapa_repos, usuario_gh)
        nombre_sugerido = f"CONTEXTO_{m0['sigla_archivo']}_{fecha_hoy}.txt"
    else:
        siglas = [_obtener_meta_extendida(r, mapa_repos, usuario_gh)["corto"] for r in repos_seleccionados[:4]]
        suf = "_".join(siglas)
        if len(repos_seleccionados) > 4:
            suf += f"_Y_{len(repos_seleccionados) - 4}_MAS"
        nombre_sugerido = f"CONTEXTO_MULTIRAMO_{suf}_{fecha_hoy}.txt"

    nombre_final = st.text_input(
        "Nombre del archivo .TXT unificado:",
        value=nombre_sugerido,
        key="ext_fname_out",
    )

    # Detectar disparo automático desde enlaces del README (?repo=...&auto=1 o &parts=N&part=K&auto=1)
    firma_auto = f"{repo_param_raw}|{modo_profundidad}|{parts_desde_url}|{part_param_raw}"
    ejecutar_auto = bool(
        (repo_desde_url or es_all_url)
        and auto_param_raw in ("1", "true", "yes", "si")
        and st.session_state.get("ext_auto_compiled_key") != firma_auto
    )

    clic_manual = st.button(
        "COMPILAR SUPER CONTEXTO DE LOS REPOSITORIOS SELECCIONADOS",
        type="primary",
        use_container_width=True,
        key="ext_btn_run",
    )

    if clic_manual or ejecutar_auto:
        if ejecutar_auto:
            repos_objetivo = list(nombres_disp) if es_all_url else [repo_desde_url]
            if es_all_url:
                nombre_final = f"CONTEXTO_PORTAFOLIO_{tag_modo}_{fecha_hoy}.txt"
            else:
                m_auto = _obtener_meta_extendida(repo_desde_url, mapa_repos, usuario_gh)
                nombre_final = f"CONTEXTO_{m_auto['sigla_archivo']}_{fecha_hoy}.txt"
        else:
            repos_objetivo = list(repos_seleccionados)

        if not repos_objetivo:
            st.warning("Selecciona al menos un repositorio.")
        else:
            lista_resumen = "\n".join(
                f"  * {r} [{_obtener_meta_extendida(r, mapa_repos, usuario_gh).get('categoria', '-')}] -> "
                f"{_obtener_meta_extendida(r, mapa_repos, usuario_gh)['ramo']}"
                for r in repos_objetivo
            )
            encabezado = (
                "=" * 94 + "\n"
                f"SUPER EXTRACCIÓN DE CONTEXTO ({len(repos_objetivo)} REPOSITORIOS) — {modo_profundidad}\n"
                f"Usuario GitHub: {usuario_gh} | Fecha: {fecha_hoy}\n"
                "Repositorios incluidos:\n"
                f"{lista_resumen}\n"
                + "=" * 94 + "\n\n"
            )

            bloques_por_repo = []
            filas_stats = []
            unidades_totales = []
            meta_packs = []
            barra = st.progress(0.0, text="Descargando repositorios en memoria desde GitHub...")

            for idx, r_nom in enumerate(repos_objetivo):
                barra.progress(idx / len(repos_objetivo), text=f"Procesando {r_nom} ({idx + 1}/{len(repos_objetivo)})...")
                r_obj = mapa_objetos.get(r_nom, {"name": r_nom, "default_branch": "main"})
                txt_r, stat_r, unidades_r, meta_r = extraer_repo_segun_modo(
                    usuario=usuario_gh,
                    repo_info=r_obj,
                    mapa_repos=mapa_repos,
                    modo_profundidad=modo_profundidad,
                    token=token_gh,
                    incluir_literatura=incluir_lit_en_txt,
                    fn_formatear_cuadrilla=fn_formatear_cuadrilla,
                    limpiar_ruido_ia=limpiar_ruido_ia,
                )
                bloques_por_repo.append((r_nom, txt_r))
                filas_stats.append(stat_r)
                unidades_totales.extend(unidades_r)
                meta_packs.append(meta_r)

            if incluir_boveda_moodle and callable(fn_cargar_boveda):
                nom_bov, txt_bov, _ = fn_cargar_boveda()
                if txt_bov:
                    b_txt = f"\n### BÓVEDA MOODLE ({nom_bov})\n" + txt_bov
                    bloques_por_repo.append(("BOVEDA_MOODLE_DESTILADA", b_txt))
                    unidades_totales.append({
                        "repo": "BOVEDA_MOODLE_DESTILADA",
                        "ruta": f"BOVEDA_MOODLE_DESTILADA/{nom_bov}",
                        "texto": b_txt,
                        "bytes": len(b_txt.encode("utf-8")),
                    })
                    filas_stats.append({
                        "Repositorio": f"Bóveda Moodle ({nom_bov})",
                        "Categoría": "Literatura Destilada",
                        "Visibilidad": "Servidor",
                        "Entrypoint": nom_bov,
                        "Archivos Extraídos": 1,
                        "Tamaño (KB)": round(len(txt_bov.encode("utf-8")) / 1024.0, 1),
                        "Tokens Est.": int(len(txt_bov) / 4),
                    })

            barra.progress(1.0, text="Compilación completada.")

            texto_unificado = encabezado + "\n".join(c for _, c in bloques_por_repo)
            bytes_unificado = texto_unificado.encode("utf-8")
            kb_total = len(bytes_unificado) / 1024.0

            partes_auto_sugeridas = (
                max(2, min(MAX_PARTES_EQUITATIVAS, math.ceil(kb_total / float(kb_objetivo_actual))))
                if kb_total > kb_objetivo_actual
                else 2
            )
            n_partes_init = parts_desde_url if parts_desde_url > 1 else partes_auto_sugeridas

            partes_eq = construir_partes_equitativas(
                unidades_totales=unidades_totales,
                meta_packs=meta_packs,
                encabezado_global=encabezado,
                fecha_hoy=fecha_hoy,
                num_partes=n_partes_init,
            )

            zip_por_repo = _crear_zip_por_repo(bloques_por_repo, encabezado, fecha_hoy)
            zip_tomos = _crear_zip_de_partes(partes_eq, nombre_final, fecha_hoy)

            st.session_state["ext_res"] = {
                "nombre_txt": nombre_final,
                "bytes_txt": bytes_unificado,
                "zip_por_repo": zip_por_repo,
                "zip_tomos": zip_tomos,
                "num_tomos": len(partes_eq),
                "partes_eq": partes_eq,
                "unidades_totales": unidades_totales,
                "meta_packs": meta_packs,
                "encabezado": encabezado,
                "stats": filas_stats,
                "fecha": fecha_hoy,
                "repos_objetivo": repos_objetivo,
                "repo_url_key": "ALL" if len(repos_objetivo) > 1 else repos_objetivo[0],
                "kb_objetivo": kb_objetivo_actual,
            }
            st.session_state["ext_n_partes_ui"] = n_partes_init
            st.session_state["ext_num_partes_input"] = n_partes_init
            st.session_state["ext_last_kb_obj"] = kb_objetivo_actual

            if ejecutar_auto:
                st.session_state["ext_auto_compiled_key"] = firma_auto
                st.session_state["ext_disparar_js_meta"] = {
                    "parts": parts_desde_url,
                    "part": part_desde_url,
                    "es_zip": part_es_zip,
                }

    if "ext_res" in st.session_state:
        res_c = st.session_state["ext_res"]
        df_st = pd.DataFrame(res_c["stats"])
        kb_tot = len(res_c["bytes_txt"]) / 1024.0
        tok_tot = int(df_st["Tokens Est."].sum()) if not df_st.empty else 0

        # Disparo automático por JS respetando parts y part de la URL
        meta_js = st.session_state.pop("ext_disparar_js_meta", None)
        if meta_js:
            p_tot_js = meta_js["parts"]
            p_num_js = meta_js["part"]
            if p_tot_js > 1:
                partes_js = res_c["partes_eq"]
                if len(partes_js) != p_tot_js:
                    partes_js = construir_partes_equitativas(
                        res_c["unidades_totales"],
                        res_c["meta_packs"],
                        res_c["encabezado"],
                        res_c["fecha"],
                        p_tot_js,
                    )
                if meta_js["es_zip"]:
                    raiz_z = re.sub(r"\.txt$", "", res_c["nombre_txt"], flags=re.IGNORECASE)
                    nom_z = f"{raiz_z}_{p_tot_js}_PARTES.zip"
                    bytes_z = _crear_zip_de_partes(partes_js, res_c["nombre_txt"], res_c["fecha"])
                    _disparar_descarga_automatica_js(bytes_z, nom_z, mime_type="application/zip")
                    st.info(
                        f"Descarga automática iniciada: **`{nom_z}`** ({p_tot_js} partes equitativas). "
                        "Si el navegador la bloqueó, usa el botón de descarga inferior."
                    )
                else:
                    obj_p = partes_js[p_num_js - 1]
                    nom_p = _nombre_archivo_parte(res_c["nombre_txt"], p_num_js, p_tot_js)
                    _disparar_descarga_automatica_js(obj_p["bytes"], nom_p, mime_type="text/plain;charset=utf-8")
                    st.info(
                        f"Descarga automática iniciada: **`{nom_p}`** "
                        f"(Parte {p_num_js}/{p_tot_js} — {obj_p['kb']:,.1f} KB, {obj_p['n_archivos']} archivos). "
                        "Si el navegador la bloqueó, pulsa el botón de esta parte más abajo."
                    )
            else:
                _disparar_descarga_automatica_js(res_c["bytes_txt"], res_c["nombre_txt"])
                st.info(
                    f"Descarga automática iniciada para **`{res_c['nombre_txt']}` ({kb_tot:,.1f} KB).** "
                    "Si tu navegador bloqueó la ventana emergente, pulsa el botón **1. DESCARGAR TODO EN 1 .TXT** aquí abajo."
                )

        st.success(
            f"Compilación lista: **{res_c['nombre_txt']}** — {kb_tot:,.1f} KB totales (~{tok_tot:,} tokens estimados)."
        )
        st.dataframe(df_st, use_container_width=True, hide_index=True)

        # ----------------------------------------------------------------------
        # REPARTO EQUITATIVO INTERACTIVO (2, 3, 4... PARTES SIN CORTAR ARCHIVOS)
        # ----------------------------------------------------------------------
        st.markdown("#### Descarga en Partes Equitativas por Peso (ideal para chats de IA sin recortes)")
        recomendado = max(1, math.ceil(kb_tot / float(kb_objetivo_actual)))
        recomendado_widget = max(2, min(MAX_PARTES_EQUITATIVAS, recomendado))

        # Si el usuario cambió el perfil de KB objetivo arriba, sincronizar altiro la cajita de partes
        if st.session_state.get("ext_last_kb_obj") != kb_objetivo_actual:
            st.session_state["ext_num_partes_input"] = recomendado_widget
            st.session_state["ext_n_partes_ui"] = recomendado_widget
            st.session_state["ext_last_kb_obj"] = kb_objetivo_actual
        elif "ext_num_partes_input" not in st.session_state:
            st.session_state["ext_num_partes_input"] = recomendado_widget

        c_eq1, c_eq2 = st.columns([1.1, 2.9])
        with c_eq1:
            n_partes_sel = st.number_input(
                "Cantidad de partes equitativas:",
                min_value=2,
                max_value=MAX_PARTES_EQUITATIVAS,
                step=1,
                key="ext_num_partes_input",
            )
        partes_act = res_c["partes_eq"]
        if len(partes_act) != int(n_partes_sel):
            partes_act = construir_partes_equitativas(
                res_c["unidades_totales"],
                res_c["meta_packs"],
                res_c["encabezado"],
                res_c["fecha"],
                int(n_partes_sel),
            )
            res_c["partes_eq"] = partes_act
            res_c["num_tomos"] = len(partes_act)
            res_c["zip_tomos"] = _crear_zip_de_partes(partes_act, res_c["nombre_txt"], res_c["fecha"])

        with c_eq2:
            if recomendado == 1:
                st.caption(
                    f"Con el tope elegido (~{kb_objetivo_actual} KB/parte), **cabe completo en 1 solo `.TXT`** "
                    f"({kb_tot:,.1f} KB). Usa el botón 1 abajo o divídelo aquí en 2+ partes si prefieres."
                )
            else:
                st.caption(
                    f"Sugerencia auto-cargada (~{kb_objetivo_actual} KB/parte para evitar recortes en chat): "
                    f"**{recomendado} parte(s)**. Cada `.TXT` mantiene los archivos `.py` enteros e incluye el inventario global."
                )

        cols_p = st.columns(min(4, len(partes_act)))
        for idx_p, p_obj in enumerate(partes_act):
            nom_p = _nombre_archivo_parte(res_c["nombre_txt"], p_obj["parte"], p_obj["total"])
            with cols_p[idx_p % len(cols_p)]:
                st.download_button(
                    label=f"Parte {p_obj['parte']}/{p_obj['total']} ({p_obj['kb']:,.0f} KB · {p_obj['n_archivos']} arch.)",
                    data=p_obj["bytes"],
                    file_name=nom_p,
                    mime="text/plain",
                    use_container_width=True,
                    key=f"ext_dl_eq_{p_obj['parte']}_{p_obj['total']}",
                )

        with st.expander("Ver qué archivos quedaron en cada parte + links listos para tu README.md", expanded=False):
            df_partes = pd.DataFrame([
                {
                    "Parte": f"{p['parte']} / {p['total']}",
                    "Peso (KB)": p["kb"],
                    "Archivos": p["n_archivos"],
                    "Contenido incluido": ", ".join(os.path.basename(a) for a in p["archivos"]),
                }
                for p in partes_act
            ])
            st.dataframe(df_partes, use_container_width=True, hide_index=True)

            repo_rk = res_c["repo_url_key"]
            links_md = " · ".join(
                f"[{p['parte']}/{p['total']}]({HUB_PUBLIC_URL}?repo={repo_rk}&parts={p['total']}&part={p['parte']}&auto=1)"
                for p in partes_act
            )
            st.caption("Copia y pega esto en la columna **Accesos Directos** de tu `README.md`:")
            st.code(f"TXT ({links_md})", language="markdown")

        st.divider()
        d1, d2, d3 = st.columns(3)
        with d1:
            st.download_button(
                label=f"1. DESCARGAR TODO EN 1 .TXT ({kb_tot:,.0f} KB)",
                data=res_c["bytes_txt"],
                file_name=res_c["nombre_txt"],
                mime="text/plain",
                type="primary",
                use_container_width=True,
                key="ext_dl_one",
            )
        with d2:
            st.download_button(
                label="2. DESCARGAR .ZIP (1 .TXT por Repo)",
                data=res_c["zip_por_repo"],
                file_name=f"REPOS_SEPARADOS_{res_c['fecha']}.zip",
                mime="application/zip",
                use_container_width=True,
                key="ext_dl_zip_repo",
            )
        with d3:
            st.download_button(
                label=f"3. DESCARGAR {len(partes_act)} PARTES EN 1 .ZIP",
                data=res_c["zip_tomos"],
                file_name=f"CONTEXTO_EN_{len(partes_act)}_PARTES_{res_c['fecha']}.zip",
                mime="application/zip",
                use_container_width=True,
                key="ext_dl_zip_tomos",
            )
