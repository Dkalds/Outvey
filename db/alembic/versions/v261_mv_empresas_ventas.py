"""v261: el orden de ``/empresas`` no cuenta los techos de acuerdos marco.

Revision ID: v261_mv_empresas_ventas
Revises: v260_resultados_sin_adjudicar
Create Date: 2027-01-02

Medido en producción el 2027-01-02: 3.326 de 135.765 adjudicaciones son de un acuerdo
marco o de un SDA. Lo adjudicado ahí es un techo, no una venta, y con él una empresa con
un marco de 444 M€ encabeza el directorio. Tampoco cuentan la fila que repite la misma
empresa con otro NIF (son 25, y suman 59 M€), los contratos menores ni lo que el radar no
enseña: la vista suma lo mismo que la ficha de la empresa en Competencia.

La vista es nueva en vez de cambiar ``empresas_agregados`` (``v221``): Postgres no deja
cambiar el cuerpo de una vista materializada y un ``DROP`` no es aditivo (ADR-047). El
código lee esta desde el mismo PR; la anterior la borra otra migración, 7 días después.

Downgrade: borra la vista; sin ella ``/empresas`` ordena con el agregado en vivo.
"""

from __future__ import annotations

from alembic import op

revision: str = "v261_mv_empresas_ventas"
down_revision: str | None = "v260_resultados_sin_adjudicar"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

VISTA = "empresas_ventas"

#: Cuerpo congelado: el agregado de ``db/repositories/empresas.py::_LISTA_SELECT``.
CUERPO = (
    "SELECT e.empresa_id, COUNT(a.id) AS n_adjudicaciones, "
    "COALESCE(SUM(a.importe_adjudicado), 0) AS importe_total "
    "FROM empresas e LEFT JOIN adjudicaciones a ON a.empresa_id = e.empresa_id "
    "AND a.licitacion_id NOT IN "
    "(SELECT licitacion_id FROM licitaciones_duplicados WHERE status = 'confirmed') "
    "AND EXISTS (SELECT 1 FROM licitaciones l WHERE l.id_externo = a.licitacion_id "
    "AND ((((COALESCE(l.analysis_universe, 'technology_observed') = 'technology_observed' "
    "OR l.analysis_universe IN ('galicia_rss_recent_technology_observed', "
    "'euskadi_rss_recent_technology_observed') "
    "OR (l.tecnologia IS NOT NULL AND l.tecnologia <> '') "
    "OR (l.ml_tecnologias IS NOT NULL AND l.ml_tecnologias <> '')) "
    "OR l.inclusion_reason = 'cpv_ti_universe') AND l.estado IS DISTINCT FROM 'AGR') "
    "AND (a.licitacion_id IS NULL OR substr(a.licitacion_id, 1, 15) <> 'placsp_menores:') "
    "AND (a.licitacion_id IS NULL OR (CASE WHEN l.sistema_contratacion IS NULL "
    "THEN COALESCE(l.titulo, '') !~* "
    "'^[^a-z0-9]*((exp[^ ]* +(n[^ ]* +)?)?[^ ]*[0-9][^ ]* [^a-z0-9]*)?"
    "(acuerdo +marco|acord +marc|acordo +marco)(?! *(n[^ ]* *)?[0-9])' "
    "ELSE l.sistema_contratacion NOT IN ('marco', 'sda') END)))) "
    "AND NOT EXISTS (SELECT 1 FROM adjudicaciones repe "
    "WHERE repe.licitacion_id = a.licitacion_id "
    "AND repe.importe_adjudicado = a.importe_adjudicado "
    "AND repe.lote_id IS NOT DISTINCT FROM a.lote_id AND repe.id < a.id "
    "AND repe.empresa_id + 0 = a.empresa_id) "
    "GROUP BY e.empresa_id"
)


def upgrade() -> None:
    op.execute("SET statement_timeout = 0")
    op.execute(f"CREATE MATERIALIZED VIEW IF NOT EXISTS {VISTA} AS {CUERPO}")
    # ÚNICO y no a secas: es el requisito de `REFRESH ... CONCURRENTLY`. Sin
    # CONCURRENTLY: nadie lee la vista hasta que esta transacción acaba.
    op.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS uq_{VISTA}_empresa ON {VISTA} (empresa_id)")
    op.execute(
        f"CREATE INDEX IF NOT EXISTS idx_{VISTA}_importe ON {VISTA} (importe_total, empresa_id)"
    )
    op.execute(
        f"CREATE INDEX IF NOT EXISTS idx_{VISTA}_contratos "
        f"ON {VISTA} (n_adjudicaciones, empresa_id)"
    )
    op.execute(f"ANALYZE {VISTA}")
    op.execute("RESET statement_timeout")


def downgrade() -> None:
    op.execute(f"DROP MATERIALIZED VIEW IF EXISTS {VISTA}")
