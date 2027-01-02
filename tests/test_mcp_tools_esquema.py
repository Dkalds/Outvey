"""Glosario y tools de esquema del MCP: lo que no necesita Postgres (unitarios)."""

from __future__ import annotations

import re
from typing import Any, get_type_hints
from unittest.mock import Mock

import pytest

from db.consulta_libre import ResultadoConsulta
from mcp_server.catalogo import CATALOGO
from mcp_server.prompts import cuota_mercado_empresa
from mcp_server.servidor import _INSTRUCCIONES
from mcp_server.tools import ErrorHerramienta
from mcp_server.tools import esquema as mod
from mcp_server.tools.consulta import consultar_sql
from mcp_server.tools.esquema import describir_tabla, glosario
from tests.glosario import ejemplos_sql_del_glosario


@pytest.mark.parametrize(
    "tabla",
    ['users"; --', "api_keys", "pg_shadow", "LICITACIONES", "", "mcp_oauth_tokens"],
)
def test_describir_tabla_rechaza_fuera_de_catalogo(tabla: str) -> None:
    with pytest.raises(ErrorHerramienta) as e:
        describir_tabla(tabla)
    assert "describir_esquema" in (e.value.pista or "")


def test_el_error_lista_las_tablas_validas_y_no_repite_basura() -> None:
    hostil = "x" * 5_000
    with pytest.raises(ErrorHerramienta) as e:
        describir_tabla(hostil)
    assert "licitaciones" in (e.value.pista or "")
    assert hostil not in e.value.mensaje
    assert len(e.value.mensaje) < 300


@pytest.mark.parametrize(
    "fragmento",
    [
        "canónica",
        "licitaciones_duplicados",
        "importe_adjudicado",
        "importe_tipo",
        "con_iva",
        "estado",
        "id_externo",
        "NIF",
        "DIR3",
        "organization_id",
        "pursuit",
        "tecnologia",
        "text",
        # Están en la vista de contar y no son licitaciones: tiene que decir cómo apartarlas.
        "fuente <> 'placsp_menores'",
    ],
)
def test_glosario_cubre(fragmento: str) -> None:
    assert fragmento in glosario()


@pytest.mark.parametrize(
    "texto",
    [
        *(
            sql
            for sql in ejemplos_sql_del_glosario()
            # Con una tecnología o un plazo vivo ya no salen: un contrato menor no los lleva.
            if "licitaciones_unicas" in sql and not re.search("tecnologia|fecha_limite", sql)
        ),
        cuota_mercado_empresa("ACME"),
        _INSTRUCCIONES,
        CATALOGO["licitaciones_unicas"].descripcion,
        get_type_hints(consultar_sql, include_extras=True)["sql"].__metadata__[0].description,
    ],
)
def test_lo_que_cuenta_licitaciones_aparta_los_contratos_menores(texto: str) -> None:
    assert re.search(r"fuente (<> 'placsp_menores'|NOT IN \('ted', 'placsp_menores'\))", texto)


def test_glosario_es_compacto_y_se_lee_una_sola_vez() -> None:
    assert len(glosario().splitlines()) < 250
    assert glosario() is glosario()


@pytest.fixture()
def _cache_limpia(monkeypatch: pytest.MonkeyPatch) -> Any:
    mod.limpiar_cache_esquema()
    monkeypatch.setenv("MCP_DATABASE_URL", "postgresql://mcp@localhost/cache_test")
    yield
    mod.limpiar_cache_esquema()


def test_describir_esquema_cachea_las_filas_aproximadas(
    _cache_limpia: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    filas = Mock(side_effect=lambda tablas: dict.fromkeys(tablas, 10))
    monkeypatch.setattr(mod, "filas_aproximadas", filas)
    mod.describir_esquema(incluir_glosario=False)
    mod.describir_esquema(incluir_glosario=False)
    assert filas.call_count == 1


def test_describir_tabla_cachea_metadatos_y_pide_un_ejemplo_fresco(
    _cache_limpia: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    indice = {
        "nombre": "licitaciones_pkey",
        "metodo": "btree",
        "unico": True,
        "primaria": True,
        "columnas": ["id"],
        "definicion": "CREATE UNIQUE INDEX licitaciones_pkey ON licitaciones (id)",
    }
    columna = {"nombre": "id", "tipo": "integer", "nulo": False}
    inspeccionar = Mock(return_value=([columna], [], [indice], None))
    ejemplo = Mock(return_value=ResultadoConsulta(["id"], [[2]], 1, False, 1))
    monkeypatch.setattr(mod, "inspeccionar_tabla", inspeccionar)
    monkeypatch.setattr(mod, "ejemplo_de", ejemplo)

    sin_ejemplo = describir_tabla("licitaciones", incluir_ejemplo=False)
    assert "ejemplo" not in sin_ejemplo and sin_ejemplo["indices"]
    assert inspeccionar.call_args.kwargs["incluir_ejemplo"] is False
    assert inspeccionar.call_count == 1 and ejemplo.call_count == 0

    con_ejemplo = describir_tabla("licitaciones", incluir_ejemplo=True)
    assert inspeccionar.call_count == 1 and ejemplo.call_count == 1
    assert con_ejemplo["ejemplo"]["filas"] == [[2]]
