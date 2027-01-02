"""v261: ``empresas_ventas`` cuenta lo mismo que el listado de ``/empresas``.

Qué cuentan esas cifras y el orden lo fijan ``tests/test_empresas_repository.py`` y
``tests/test_mercado_cableado.py``.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from db.alembic.versions import v261_mv_empresas_ventas as migracion
from db.database import connect
from db.repositories import empresas


def test_la_vista_lleva_la_condicion_del_listado() -> None:
    assert migracion.VISTA == empresas.VISTA_AGREGADOS
    assert f"a.empresa_id = e.empresa_id AND {empresas._ADJ_CUENTA} " in migracion.CUERPO


@pytest.mark.schema_propio  # recrea la vista
def test_ida_y_vuelta(tmp_db: object) -> None:
    def vistas() -> set[str]:
        filas = c.execute(
            "SELECT matviewname FROM pg_matviews WHERE schemaname = current_schema()"
        ).fetchall()
        return {f[0] for f in filas} & {"empresas_agregados", migracion.VISTA}

    with connect() as c, patch.object(migracion, "op") as op_falso:
        op_falso.execute.side_effect = c.execute
        migracion.downgrade()
        assert vistas() == {"empresas_agregados"}
        for _ in range(2):
            migracion.upgrade()
            assert vistas() == {"empresas_agregados", migracion.VISTA}
        indices = c.execute(
            "SELECT indexname FROM pg_indexes "
            "WHERE schemaname = current_schema() AND tablename = %s",
            (migracion.VISTA,),
        ).fetchall()
        assert {i[0] for i in indices} == {
            "uq_empresas_ventas_empresa",
            "idx_empresas_ventas_importe",
            "idx_empresas_ventas_contratos",
        }
