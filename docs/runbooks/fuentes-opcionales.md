# Fuentes opcionales: cómo se encienden y cómo se comprueban

Las fuentes con `estado="opcional"` en `REGISTERED_SOURCES`
(`shared/fuentes.py`) pueden estar apagadas a propósito. Cada una
tiene una variable: sin ella, el conector escribe `disabled` en
`source_ingestion_health`, termina en 0 y el healthcheck la cuenta como
`apagada`, sin alertar. Corren en cada pasada de `scrape-daily.yml` (y en el
job `daily_atom` del worker) aunque estén apagadas, precisamente para dejar esa
fila: sin ella constarían como «sin registro».

| Fuente | Variable | Para encenderla | Por defecto |
|---|---|---|---|
| `pscp` | `PSCP_DATASET_ID` | id del dataset Socrata (`scripts/probe_pscp.py`) | lo decide la variable de repo |
| `placsp_agregadas` | `PLACSP_AGREGADAS_ATOM_URL` | `URL_SINDICACION_1044` de `scraper/connectors/placsp_agregadas.py` | **encendida** desde el 2026-11-04 (la URL es el valor por defecto de `config/settings.py`; el workflow solo la pisa si la variable de repo está definida); `off` la apaga |
| `placsp_menores` | `PLACSP_MENORES_ATOM_URL` | `URL_SINDICACION_1143` de `scraper/connectors/placsp_menores.py` | **encendida** desde el 2027-01-02, igual que agregadas; `off` la apaga |
| `placsp_consultas` | `PLACSP_CONSULTAS_ATOM_URL` | `URL_SINDICACION_1403` de `scraper/connectors/placsp_consultas.py` | **encendida** desde el 2026-12-30, igual que agregadas; `off` la apaga |

Dónde se fija cada variable: en GitHub, *Settings → Secrets and variables →
Actions → Variables* (el workflow las lee con `vars.`). Si el cron ya vive en el
worker ([cutover-cron-al-worker.md](cutover-cron-al-worker.md)), además como
variable de entorno del servicio worker en Render. Apagar PSCP es vaciarla. Las tres
de PLACSP llevan su URL por defecto y se apagan con el valor `off`, en los dos sitios.
No las dejes vacías: en GitHub el workflow no exporta una variable vacía y la fuente
sigue encendida; en Render la vacía llega tal cual y la apaga. Para volver al valor por
defecto, en Render se borra la variable.

## Sindicaciones de PLACSP: agregadas (1044) y contratos menores (1143)

Escritas el 2026-10-12. **Agregadas se encendió el 2026-11-04 y menores el
2027-01-02** (pasos 1 a 3 hechos en el código; queda el 4 tras la primera pasada en
producción). Qué hace cada una está en el docstring de su módulo; lo operativo:

1. **Decidir.** Las dos tocan exclusiones publicadas en `/cobertura`
   (`FUERA_DE_ALCANCE`: «Contratos menores como oportunidad» y «Portales
   autonómicos no integrados»). Al encender o apagar, actualizá esa entrada y el
   `alcance` de la fuente en `REGISTERED_SOURCES`. Para agregadas, medí antes el
   solape con `make medir-solape`
   ([regional-source-coverage.md](../regional-source-coverage.md)).
2. **Validar la URL sin escribir nada.** Las dos URL se verificaron el
   2026-10-24 (`GET` 200 `application/atom+xml`; un `HEAD` cierra la conexión, no
   lo uses) y las fixtures de los tests son ya recortes reales
   (`tests/fixtures/placsp_sindicaciones/README.md`). Antes de encender, repetilo
   desde la máquina que correrá el conector:

   ```bash
   python -m scraper.connectors.placsp_agregadas --check --dump agregadas.atom
   python -m scraper.connectors.placsp_menores --check --dump menores.atom
   ```

   Resultado del 2026-10-24: menores, 498 entradas en la primera página y 13
   admitidas por el filtro; agregadas, 283 y 25. Tiene que contar entradas y
   alguna admitida. Con 0 entradas, mirá el volcado: o la URL no es la del feed, o
   su contenido no es CODICE como el del feed principal, que es lo que asume el
   parser. (`--check` imprime un traceback de `tecnologias_keywords_lectura_fallida`
   si no hay `DATABASE_URL`: es un aviso, el filtro cae al diccionario estático. Sin base
   cuenta además en `errores` los avisos de otro sector, porque no puede mirar si alguien
   los sigue.)
3. **Fijar la variable** con la URL validada.
4. **Comprobar tras la primera pasada:** el resumen de conectores del run
   (`placsp_agregadas` / `placsp_menores` en `success`), el log
   `connector_run_done` con sus contadores por motivo
   (`placsp_agregadas_fuera_de_universo`,
   `placsp_menores_estado_cerrado_por_defecto`…) y la fila de
   `source_ingestion_health` con `status = 'success'`.

La primera pasada, sin cursor, lee solo la primera página (500 entradas), como
el feed principal. El histórico viene de los ZIP mensuales de cada sindicación
(`..._AAAAMM.zip`). Agregadas lo tiene desde el 2026-11-04: `python -m scraper.connectors.placsp_agregadas --desde YYYY-MM --hasta YYYY-MM`, o el workflow manual `historico-agregadas.yml` (hoy `operaciones-datos.yml`, operacion `historico-agregadas`), que después vuelve a pasar TED para emparejar sus avisos; nunca pisa una fila que ya existe ni mueve el cursor del feed. Menores no lo tiene. Volumen medido (20 páginas de
cada feed, 2026-10-24): menores publican ~2.500 entradas al día (~5 páginas) y
admite el filtro un 2,4 %; agregadas ~2.300 al día y admite un 7,8 %. Repetido en
menores al encenderla, con 45 páginas (22.166 entradas, del 18 al 31 de diciembre de
2026): admite 604, un 2,7 %, y el peor día son unas 4.500 entradas, nueve páginas de 5 a
14 s cada una. Caben en los seis minutos que tiene para leer
(`PRESUPUESTO_ATOM_S`), dentro de los diez de su step. No tiene purga, como el resto de
`licitaciones`: son unas 50 filas al día.

**Identidad de los menores (decidida el 2027-01-02).** El `id_externo` es
`placsp_menores:<número>`, el del `<id>` Atom de la entrada
(`…/datosAbiertosMenores/<número>`). El de expediente no vale: lo repiten órganos
distintos (327 de 9.563) y puede traer el NIF de una persona. El de la entrada es uno por
contrato y no cambia: en 22.663 entradas del 17 al 31 de diciembre de 2026, 22.572 pares
(órgano, expediente) y otros tantos números, uno a uno, también en las 88
actualizaciones. Se cambió antes de encenderla, así que no hay filas que migrar. Una
entrada sin él se descarta y se cuenta en `placsp_menores_sin_id_de_entrada`. El
conector no lee las bajas del feed (`deleted-entry`): 37 en esa muestra.

**Qué cambia en el producto al encender contratos menores.** La ficha de un órgano
enseña aparte, en «Contratos menores», qué empresas trabajan ya con él. Nada en el
Radar, el listado, la superficie pública ni el clasificador: se guardan cerrados, sin
plazo, con universo propio y sin etiqueta de tecnología, que ningún paso posterior les
pone (`UNIVERSOS_SIN_ETIQUETA`). Las consultas sin filtro de universo los apartan una a
una con `excluir_contratos_menores_sql`: los KPI del Resumen, las exportaciones, la
búsqueda, Competencia, los movimientos y los avisos de las empresas vigiladas, «Tu
historial», las referencias sugeridas, los similares, la tasa de anulación, lo que vuelve a
salir tras quedar desierto, cuándo se espera el concurso siguiente, el nombre de las empresas
y las muestras de etiquetado. Las alertas no lo necesitan: exigen un expediente abierto o con plazo.
`tests/test_contratos_menores_fuera.py` prueba una lista escrita a mano: una consulta
nueva hay que añadirla. Lo que queda: sus adjudicaciones se enlazan al maestro de
empresas, así que quien solo gana menores tiene ficha, que dice que ahí no se cuentan; y
quien tenga el identificador de un menor abre la suya. Por el MCP interno se ven todos: el glosario dice cómo apartarlos. **Al encender
agregadas**, sus
convocatorias abiertas entran en el Radar como cualquier otra de PLACSP, y las que ya
entraban por otra fuente quedan marcadas como duplicadas.

**Pliegos de las agregadas.** Ninguna referencia de documento del feed real
apunta a PLACSP: de 1.057, 544 son de `contractaciopublica.cat` (en la allowlist
por PSCP, se guardan), 346 de `www.contratacion.euskadi.eus` y 167 de
`contratos-publicos.comunidad.madrid` (fuera de ella: se descartan y se cuentan en
`placsp_agregadas_documentos_de_otro_host`). El propietario amplió
`DOCUMENT_ALLOWED_HOSTS` a esos dos hosts el 2026-11-04. Si Render fija la
variable a mano, hay que añadirlos allí también: si no, la descarga bajo demanda
de la API los rechaza con «Host no incluido».

**Datos personales en menores.** El adjudicatario de un menor es a menudo una
persona física. Se guarda solo lo de las sociedades: un CIF válido o, sin él, una forma
societaria en el nombre («S.L.», «S.A.»). Los demás quedan sin nombre ni NIF en ninguna
tabla, log ni DLQ, con su importe y como «Persona física», si el feed trae un DNI o un
NIE, o como «Adjudicatario sin identificar». Entre estos van quienes se llaman como sus
miembros (comunidades de bienes, sociedades civiles, herencias, sociedades colectivas y
comanditarias: CIF de letra C, D, E o J, u otra si lo dice el nombre), una UTE con algún
miembro que no sea sociedad, quien figura junto a su representante y la sociedad con alguien
más en el nombre («ANA RUIZ / ACME SL»). Esto último se lleva alguna marca escrita igual
(«Acme S.L. - Acme Tecnologías»): cuatro de los 623 de abajo. El título se guarda
solo si todos los adjudicatarios son sociedades, sin los NIF de persona que traiga; si no,
es «Contrato menor de tecnología». Ese mismo título fijo lleva el que habla de una
inscripción o una matrícula, que suele nombrar a quien asiste al curso o al congreso; se
libran «inscripción registral» y los lectores de matrículas. También lo lleva el que compra
algo para una persona concreta («tableta para alumna…») o dice qué necesita por su salud o
para valerse («paciente con nº de expediente…»), aunque no la nombre; los colectivos
(«alumnado con necesidades educativas») conservan el suyo. Y el que lleva un nombre de persona:
con tratamiento («D.», «Sra.») o con un nombre de pila de los corrientes y su apellido
(`_PILA`, en `shared/normalization.py`). Uno poco corriente y sin tratamiento queda, y el de un
colegio («IES Andrés Laguna») también se tapa. Si una corrección cambia a la sociedad por una persona, se quitan también
su empresa y los títulos anteriores del historial. El número de expediente no se guarda nunca,
ni el contacto del anuncio ni la explicación de por qué un lote quedó desierto.
De los 623 admitidos del 17 al 31 de diciembre de 2026, 97 llevan el título fijo: tres por una
inscripción, uno por una necesidad, cuatro por el nombre de un sitio y 89 por su adjudicatario
(entre todos, 31 persona física, 58 sin identificar y un contrato sin ninguno). Se cuentan en
`placsp_menores_persona_fisica` y `placsp_menores_sin_identificar`. Ver
[registro-tratamientos.md](../legal/registro-tratamientos.md).

## Consultas preliminares de mercado (1403)

Escrita el 2026-10-31. Alimenta la bandeja «Próximas» con las consultas
preliminares de mercado de tecnología, que el feed principal no trae (el spike
de T5 contó `DOC_CON` cero veces). No toca ninguna exclusión de
`FUERA_DE_ALCANCE`. Qué hace y por qué está en el docstring del módulo.

**Encendida desde el 2026-12-30**, sin configurar nada. Tiene step en `scrape-daily.yml` (entre menores y TED,
10 minutos) y su `Conector` en `scheduler/jobs/daily_atom.py`, que corre el
mismo paso cuando el plano de cron es el worker (ADR-012, ADR-033: un solo plano
activo). Con `PLACSP_CONSULTAS_ATOM_URL=off` escribe `disabled` y termina en 0.

1. Para validar la URL sin escribir nada:

   ```bash
   python -m scraper.connectors.placsp_consultas --check --dump consultas.atom
   ```

   Resultado del 2026-10-31: 459 entradas en la primera página (400 consultas
   distintas, del 13 de enero al 30 de octubre) y 59 admitidas por el filtro.
2. Queda comprobar tras la primera pasada en producción lo mismo que en las
   sindicaciones de arriba: `placsp_consultas` en `success` en el resumen del
   run, el log `connector_run_done` con leídas y escritas, y los cuatro
   contadores `placsp_consultas_*` de descarte.
3. Duplicados con otras fuentes: la consulta no se empareja por expediente (su
   id lleva el órgano y el `ConsultationID`, que ninguna otra fuente usa) ni,
   en el detector, por reemisión (`services.dedupe._es_consulta`). Así que en
   `licitaciones_duplicados` solo debería haber pares entre dos filas
   `placsp_consultas`; uno con otra fuente es un fallo. La vista
   `licitaciones_canonicas` sí colapsa todavía una consulta con la licitación
   del mismo órgano, CPV4, mes y título: contar esos grupos para dimensionar la
   revisión que lo arregle.

**Qué añade al producto.** Las consultas aparecen en
«Próximas» (`estado = 'CPM'`) y en los listados del universo tecnológico. No
entran en el universo puntuable del Radar: su plazo es para responder a la
consulta, no para ofertar, y va en `descripcion`, no en `fecha_limite`. Los
documentos de la consulta (`GeneralDocument`) no se guardan todavía.

## El respaldo del feed principal: ZIP mensual cuando el ATOM no avanza

No es una fuente opcional, pero vive en el mismo carril. Si el cursor `placsp`
no avanza durante `PLACSP_ATOM_PASADAS_SIN_AVANCE_ZIP` pasadas seguidas (14 por
defecto, de dos a tres días y medio; `0` lo apaga), el carril diario ingiere el ZIP del mes en
curso —y el del anterior si el hueco empezó en él— con el mismo conector que
`scrape-bulk.yml` (`scheduler/respaldo_zip_placsp.py`). El healthcheck sigue
avisando `fuente_sin_datos_nuevos:placsp`: el ATOM sigue roto y eso hay que
verlo; el respaldo solo acota el dato que se pierde.

Dónde mirarlo:

```sql
-- Pasadas seguidas sin avance y último respaldo del episodio
SELECT last_seen_updated AS cursor_atom_parado, last_entry_id AS pasadas,
       last_modified AS ultimo_respaldo, updated_at
FROM ingestion_cursors WHERE source = 'placsp_atom_respaldo_zip';

-- Cada respaldo
SELECT ts, value AS meses, detail FROM ops_events
WHERE event_type = 'placsp_atom_respaldo_zip' ORDER BY ts DESC LIMIT 10;
```

En los logs del step «Run daily scraper»: `placsp_atom_sin_avance` en cada
pasada parada y `placsp_atom_respaldo_zip` cuando cae al ZIP. Las filas que
trae llevan `fuente = bulk_AAAAMM` y su salud va en la fila de ese mes, como
las de `scrape-bulk.yml`.

**«No avanza» también es un feed lento.** El recorrido del ATOM tiene un
presupuesto de tiempo (`PRESUPUESTO_S` en `scraper/atom_live.py`, 35 de los 45
minutos del step) para que GitHub no lo mate sin escribir nada. Si lo agota antes
de llegar al cursor, escribe lo leído, conserva el cursor y deja el evento
`atom_live_tope_sin_cursor` con `stopped=time_budget` en su `detail`; esa pasada
cuenta como parada, también si no le dio ni para la primera página. En la pasada
a la que le toca el ZIP el ATOM se queda en 15 minutos, porque los dos comparten
el step.

El ZIP trae el dato, pero **no mueve el cursor**. Con un feed congelado da igual:
cuando vuelve, la pasada retoma donde se paró. Con uno lento no: cada pasada
relee desde lo más nuevo y, si el hueco no cabe en 35 minutos, no se cierra solo.
Se ve en que `fuente_sin_datos_nuevos:placsp` sigue avisando mientras
`mas_viejo_leido` de esos eventos nunca llega a `cursor`.

El conector de empresas vigiladas (`placsp_watched_company_awards`) no descarga
el feed: lee lo que acaba de bajar la pasada de PLACSP, y su cursor avanza y se
para con el de `placsp`. Si el suyo se quedó más atrás que el punto del que
partió esa pasada, salta al nuevo y deja en la DLQ una entrada
`placsp_watched_company_awards_bulk_AAAAMM` (ámbito `hueco:<fin del tramo>`) por
cada mes del tramo sin leer. El carril diario no las reintenta. Se recuperan
lanzando `scrape-bulk.yml` con `backfill_desde` y `backfill_hasta` en esos meses
(no con `months`, que va de nuevo a viejo; ver
[reingesta-unica-placsp.md](reingesta-unica-placsp.md)): al terminar vacía la DLQ.
Lanzalo desde el día siguiente al fin del tramo, porque el ZIP del mes se
regenera de madrugada; antes, la entrada sigue abierta. La recuperación no pisa
una versión más nueva ya guardada.

Su paso propio en `scrape-daily.yml` es el respaldo: si el cursor ya está al día
termina sin descargar nada (`watched_company_awards_nada_que_leer`), y si la
lectura compartida falló lee el feed por su cuenta, con 3 minutos por pasada.
Entonces cierra el hueco por tramos: su cursor guarda en
`last_entry_id` la primera página sin leer (`siguiente`) y la fecha a la que
saltará al terminar (`hasta`). Le caben una o dos páginas y el feed publica unas
seis al día, así que solo sirve para huecos cortos; la siguiente pasada
compartida encola lo que falte. Si PLACSP retira esa página (404 o 410), lo que quedaba
del hueco ya no se puede leer del feed: el cursor salta a `hasta` y queda el
evento `watched_company_awards_hueco_perdido` en `ops_events`, con el cursor
viejo y la página. Ese tramo se recupera del ZIP de los meses que toque:
`python -m scraper.connectors.watched_company_awards --bulk AAAA MM`.

Cada página deja `atom_live_page` con su número, sus entradas, sus bytes y lo que
tardó. Lo normal son 500 entradas y entre 43 y 64 s de media (medido el
2026-12-01 y el 12-12). La página en la que se acabó el tiempo deja
`atom_live_page_cut` (si era la primera, `connector_run_failed`) con los bytes
que llevaba: unos pocos KB en muchos minutos es una descarga colgada; megas, una
lenta.
