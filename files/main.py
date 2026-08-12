import os
import json
import sqlite3
from datetime import datetime

import pandas as pd
import streamlit as st

# ---------------------------------------------------------------------------
# CONFIGURACIÓN GENERAL
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="Evaluación de Presentaciones Académicas",
    page_icon="🎓",
    layout="wide",
)

# Ruta de la base de datos. En Railway se recomienda usar un Volumen montado
# en /data y definir la variable de entorno DB_PATH=/data/evaluaciones.db
# para que los datos persistan entre despliegues (ver guía de despliegue).
DB_PATH = os.environ.get("DB_PATH", "evaluaciones.db")

NOTA_MIN = 1.0
NOTA_MAX = 4.0
NOTA_STEP = 0.1

# ---------------------------------------------------------------------------
# DEFINICIÓN DE ROLES, PESOS GLOBALES Y RÚBRICAS
# ---------------------------------------------------------------------------

ROLES = {
    "Profesor": {
        "peso_global": 0.50,
        "criterios": {
            "Criterio A": 0.60,
            "Criterio B": 0.40,
        },
    },
    "Asistente Graduado": {
        "peso_global": 0.30,
        "criterios": {
            "Criterio C": 0.50,
            "Criterio D": 0.50,
        },
    },
    "Monitor": {
        "peso_global": 0.20,
        "criterios": {
            "Criterio E": 0.50,
            "Criterio F": 0.50,
        },
    },
}

ORDEN_ROLES = ["Profesor", "Asistente Graduado", "Monitor"]

# ---------------------------------------------------------------------------
# CAPA DE PERSISTENCIA (SQLite compartida entre todas las sesiones)
# ---------------------------------------------------------------------------


def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    return conn


def init_db():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS evaluaciones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            estudiante TEXT NOT NULL,
            rol TEXT NOT NULL,
            evaluador TEXT,
            criterios_json TEXT NOT NULL,
            nota_rol REAL NOT NULL,
            timestamp TEXT NOT NULL,
            UNIQUE(estudiante, rol)
        )
        """
    )
    conn.commit()
    conn.close()


def guardar_evaluacion(estudiante: str, rol: str, evaluador: str, criterios: dict, nota_rol: float):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO evaluaciones (estudiante, rol, evaluador, criterios_json, nota_rol, timestamp)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(estudiante, rol)
        DO UPDATE SET
            evaluador = excluded.evaluador,
            criterios_json = excluded.criterios_json,
            nota_rol = excluded.nota_rol,
            timestamp = excluded.timestamp
        """,
        (
            estudiante.strip(),
            rol,
            evaluador.strip() if evaluador else None,
            json.dumps(criterios),
            nota_rol,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    conn.commit()
    conn.close()


def eliminar_evaluacion(estudiante: str, rol: str):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "DELETE FROM evaluaciones WHERE estudiante = ? AND rol = ?",
        (estudiante, rol),
    )
    conn.commit()
    conn.close()


def obtener_todas_evaluaciones() -> pd.DataFrame:
    conn = get_connection()
    df = pd.read_sql_query("SELECT * FROM evaluaciones", conn)
    conn.close()
    return df


def obtener_lista_estudiantes() -> list:
    df = obtener_todas_evaluaciones()
    if df.empty:
        return []
    return sorted(df["estudiante"].unique().tolist())


def obtener_evaluacion(estudiante: str, rol: str):
    df = obtener_todas_evaluaciones()
    if df.empty:
        return None
    fila = df[(df["estudiante"] == estudiante) & (df["rol"] == rol)]
    if fila.empty:
        return None
    return fila.iloc[0]


# ---------------------------------------------------------------------------
# LÓGICA DE CÁLCULO
# ---------------------------------------------------------------------------


def calcular_nota_rol(rol: str, valores_criterios: dict) -> float:
    """Calcula la nota ponderada de un rol a partir de sus criterios individuales."""
    pesos = ROLES[rol]["criterios"]
    nota = sum(valores_criterios[c] * pesos[c] for c in pesos)
    return round(nota, 4)


def calcular_tablero_consolidado() -> pd.DataFrame:
    """Construye el tablero con el estado de cada rúbrica por estudiante
    y la nota final consolidada cuando las 3 rúbricas están completas."""
    df = obtener_todas_evaluaciones()
    estudiantes = obtener_lista_estudiantes()

    filas = []
    for estudiante in estudiantes:
        fila = {"Estudiante / Grupo": estudiante}
        notas_rol = {}
        completos = 0

        for rol in ORDEN_ROLES:
            registro = df[(df["estudiante"] == estudiante) & (df["rol"] == rol)]
            if not registro.empty:
                nota_rol = float(registro.iloc[0]["nota_rol"])
                notas_rol[rol] = nota_rol
                fila[f"{rol} ({int(ROLES[rol]['peso_global']*100)}%)"] = f"✅ {nota_rol:.2f}"
                completos += 1
            else:
                fila[f"{rol} ({int(ROLES[rol]['peso_global']*100)}%)"] = "❌ Pendiente"

        if completos == len(ORDEN_ROLES):
            nota_final = sum(
                notas_rol[rol] * ROLES[rol]["peso_global"] for rol in ORDEN_ROLES
            )
            fila["Estado"] = "Completo"
            fila["Nota Final"] = round(nota_final, 3)
        else:
            faltantes = [r for r in ORDEN_ROLES if r not in notas_rol]
            fila["Estado"] = f"Faltan: {', '.join(faltantes)}"
            fila["Nota Final"] = None

        filas.append(fila)

    columnas = (
        ["Estudiante / Grupo"]
        + [f"{rol} ({int(ROLES[rol]['peso_global']*100)}%)" for rol in ORDEN_ROLES]
        + ["Estado", "Nota Final"]
    )
    if not filas:
        return pd.DataFrame(columns=columnas)

    return pd.DataFrame(filas)[columnas]


# ---------------------------------------------------------------------------
# INTERFAZ DE USUARIO
# ---------------------------------------------------------------------------

init_db()

st.title("🎓 Sistema de Evaluación de Presentaciones Académicas")
st.caption(
    "Rúbricas ponderadas por rol · Profesor 50% · Asistente Graduado 30% · Monitor 20%"
)

with st.expander("ℹ️ Ver estructura de ponderación completa", expanded=False):
    col1, col2, col3 = st.columns(3)
    for col, rol in zip([col1, col2, col3], ORDEN_ROLES):
        with col:
            st.markdown(f"**{rol} — {int(ROLES[rol]['peso_global']*100)}% de la nota final**")
            for criterio, peso in ROLES[rol]["criterios"].items():
                st.markdown(f"- {criterio}: {int(peso*100)}%")

tab_captura, tab_resultados = st.tabs(["📝 Captura de Evaluación", "📊 Resultados Consolidados"])

# ---------------------------------------------------------------------------
# TAB 1: CAPTURA
# ---------------------------------------------------------------------------

with tab_captura:
    st.subheader("Registrar / actualizar una evaluación")

    col_rol, col_est = st.columns(2)

    with col_rol:
        rol_seleccionado = st.selectbox("Selecciona tu rol como evaluador", ORDEN_ROLES)

    with col_est:
        estudiantes_existentes = obtener_lista_estudiantes()
        opciones_estudiante = ["➕ Nuevo estudiante / grupo"] + estudiantes_existentes
        seleccion = st.selectbox("Estudiante / Grupo a evaluar", opciones_estudiante)

        if seleccion == "➕ Nuevo estudiante / grupo":
            nombre_estudiante = st.text_input("Nombre del nuevo estudiante o grupo")
        else:
            nombre_estudiante = seleccion

    evaluador = st.text_input("Nombre del evaluador (opcional)")

    st.markdown("---")
    st.markdown(f"### Rúbrica — {rol_seleccionado}")

    # Precargar valores existentes si ya hay una evaluación previa para editar
    valores_previos = None
    if nombre_estudiante:
        registro_previo = obtener_evaluacion(nombre_estudiante, rol_seleccionado)
        if registro_previo is not None:
            valores_previos = json.loads(registro_previo["criterios_json"])
            st.info(
                f"Ya existe una evaluación de **{rol_seleccionado}** para "
                f"**{nombre_estudiante}** (registrada el {registro_previo['timestamp']}). "
                "Guardar de nuevo la actualizará."
            )

    criterios_rol = ROLES[rol_seleccionado]["criterios"]
    valores_capturados = {}

    for criterio, peso in criterios_rol.items():
        valor_defecto = (
            valores_previos[criterio] if valores_previos and criterio in valores_previos else 2.5
        )
        valores_capturados[criterio] = st.slider(
            f"{criterio} (peso {int(peso*100)}% dentro de la rúbrica de {rol_seleccionado})",
            min_value=NOTA_MIN,
            max_value=NOTA_MAX,
            value=float(valor_defecto),
            step=NOTA_STEP,
            format="%.1f",
        )

    nota_calculada = calcular_nota_rol(rol_seleccionado, valores_capturados)

    st.markdown("#### Vista previa del cálculo")
    detalle = " + ".join(
        f"{valores_capturados[c]:.1f} × {int(p*100)}%" for c, p in criterios_rol.items()
    )
    st.write(f"Nota de {rol_seleccionado} = {detalle} = **{nota_calculada:.2f} / 4.0**")

    col_guardar, col_eliminar = st.columns([1, 1])

    with col_guardar:
        if st.button("💾 Guardar evaluación", type="primary", use_container_width=True):
            if not nombre_estudiante or not nombre_estudiante.strip():
                st.error("Debes indicar el nombre del estudiante o grupo antes de guardar.")
            else:
                guardar_evaluacion(
                    estudiante=nombre_estudiante,
                    rol=rol_seleccionado,
                    evaluador=evaluador,
                    criterios=valores_capturados,
                    nota_rol=nota_calculada,
                )
                st.success(
                    f"Evaluación de {rol_seleccionado} para '{nombre_estudiante}' guardada correctamente."
                )
                st.rerun()

    with col_eliminar:
        if nombre_estudiante and valores_previos is not None:
            if st.button("🗑️ Eliminar esta evaluación", use_container_width=True):
                eliminar_evaluacion(nombre_estudiante, rol_seleccionado)
                st.warning(
                    f"Evaluación de {rol_seleccionado} para '{nombre_estudiante}' eliminada."
                )
                st.rerun()

# ---------------------------------------------------------------------------
# TAB 2: RESULTADOS CONSOLIDADOS
# ---------------------------------------------------------------------------

with tab_resultados:
    st.subheader("Tablero consolidado en tiempo real")

    col_refresh, col_auto = st.columns([1, 2])
    with col_refresh:
        if st.button("🔄 Actualizar ahora", use_container_width=True):
            st.rerun()
    with col_auto:
        auto_refresh = st.checkbox(
            "Auto-actualizar cada 5 segundos (mantén esta pestaña abierta)"
        )

    tablero = calcular_tablero_consolidado()

    if tablero.empty:
        st.info("Todavía no se ha registrado ninguna evaluación.")
    else:
        total = len(tablero)
        completos = int((tablero["Estado"] == "Completo").sum())
        pendientes = total - completos

        m1, m2, m3 = st.columns(3)
        m1.metric("Estudiantes / Grupos registrados", total)
        m2.metric("Con nota final calculada", completos)
        m3.metric("Con rúbricas pendientes", pendientes)

        st.markdown("---")

        def resaltar_estado(fila):
            if fila["Estado"] == "Completo":
                return ["background-color: #d4edda"] * len(fila)
            return ["background-color: #fff3cd"] * len(fila)

        st.dataframe(
            tablero.style.apply(resaltar_estado, axis=1).format({"Nota Final": "{:.3f}"}, na_rep="—"),
            use_container_width=True,
            hide_index=True,
        )

        st.markdown("---")
        st.markdown("#### Detalle por criterio")
        estudiante_detalle = st.selectbox(
            "Selecciona un estudiante / grupo para ver el detalle de sus rúbricas",
            tablero["Estudiante / Grupo"].tolist(),
        )

        if estudiante_detalle:
            df_full = obtener_todas_evaluaciones()
            for rol in ORDEN_ROLES:
                registro = df_full[
                    (df_full["estudiante"] == estudiante_detalle) & (df_full["rol"] == rol)
                ]
                with st.expander(f"{rol} — {'✅ Completo' if not registro.empty else '❌ Pendiente'}"):
                    if registro.empty:
                        st.write("Sin evaluación registrada todavía.")
                    else:
                        r = registro.iloc[0]
                        criterios_guardados = json.loads(r["criterios_json"])
                        for c, v in criterios_guardados.items():
                            st.write(f"- {c}: {v:.1f} / 4.0 (peso {int(ROLES[rol]['criterios'][c]*100)}%)")
                        st.write(f"**Nota de {rol}: {r['nota_rol']:.2f} / 4.0**")
                        if r["evaluador"]:
                            st.caption(f"Evaluador: {r['evaluador']}")
                        st.caption(f"Registrado: {r['timestamp']}")

    if auto_refresh:
        import time

        time.sleep(5)
        st.rerun()
