---
id: ADR-057
title: "La IA redacta el borrador de la memoria técnica solo con el pliego, y el código quita lo que no se sostiene"
status: accepted
date: 2027-01-02
deciders: "Daniel Kalitovics"
related:
  - "[[ADR-028-cola-de-trabajo-y-worker]]"
  - "[[ADR-034-rls-por-tenant]]"
  - "[[ADR-040-memoria-de-la-organizacion]]"
  - "[[ADR-046-ficha-del-pliego-sin-a-revisar]]"
tags: [adr]
---

# ADR-057 — El borrador de la memoria técnica

- **Estado:** aceptado
- **Fecha:** 2027-01-02
- **Acota:** D33 del plan 2026-10 («esquema, nunca prosa»), que sigue valiendo para el
  guion de la oferta.
- **Respeta:** [ADR-040](ADR-040-memoria-de-la-organizacion.md) §C.
- **Implementa:** `services/memoria_tecnica.py`, `services/rag/borrador_memoria.py`,
  migración `v262_memoria_borrador`, CU-66 de [casos-de-uso.md](../casos-de-uso.md).

---

## Contexto

El guion de la oferta da puntos con cita y el Word de la memoria sale sin una frase
escrita. Redactar cada apartado desde cero es lo que más tiempo se lleva de una oferta, y
buena parte del texto solo desarrolla lo que el pliego pide.

El riesgo de que lo escriba un modelo es que invente: una certificación, un número de
técnicos o un proyecto que la empresa no tiene, dentro de un documento que se firma y que
el órgano puede comprobar.

## Decisión

### A. Hay prosa generada, pero es un borrador y se ve

La memoria de una oportunidad tiene un apartado por criterio de juicio de valor de la
ficha (`criterion_type = judgement`), con el peso que diga la ficha en cada momento. Sin
esos criterios no hay apartados, y se dice: no se ofrece una estructura genérica como si
fuera la del pliego. Dos lotes con el mismo nombre de criterio son dos apartados: los
distingue lo que dice cada uno, nunca el orden en que los trae la ficha. En una oportunidad
de un solo lote salen los de todos, porque la ficha no dice de qué lote es cada criterio.

El máximo de páginas se enseña, con su cita, solo si el número va unido a la palabra que lo
hace máximo, a su unidad y a un nombre: el del apartado o el de la memoria. Un «máximo 25»
sin unidad suele ser de puntos, y uno por lote, por persona o del adjudicatario no es el de
la oferta, ni el de una memoria que se entrega durante el contrato. Tampoco basta con que la
frase nombre el apartado: «la memoria, sin contar el plan de trabajo, tendrá un máximo de 30
páginas» no dice nada del plan. Si el pliego da dos cifras distintas no se elige ninguna, y el de un documento ya
retirado no se enseña: un máximo equivocado puede dejar fuera la oferta.

Lo que escribe el modelo y lo que corrige una persona van en columnas distintas: pedir
otra vez un apartado rehace lo primero y no puede tocar lo segundo. En la pantalla y en el
Word pone cuál es cuál. Un texto de la IA que alguien corrige sigue diciendo que salió de
ella, y conserva a la vista los avisos cuya frase sigue en él: mover una coma no decide un
compromiso. Nada sale de la oportunidad solo.

### B. El modelo solo recibe el pliego

Los documentos de la organización no se envían al proveedor. Se buscan con el criterio y
con los huecos del borrador, y el extracto literal sale al lado, con su fichero y su
página; lo mete en el texto una persona. Es la regla de ADR-040 §C y lo que la pantalla
promete a quien marca un documento como consultable. Además, las condiciones de la API de
prueba de NVIDIA (versión de 2025-09-19) no admiten datos confidenciales ni personales y
dicen que lo enviado se usa para mejorar sus modelos.

### C. Lo que afirma de la empresa se quita en código

El prompt pide huecos «[Completar: …]» para todo lo que dependa de la empresa, pero no se
confía en que lo cumpla. `verificar` recorre el texto frase a frase:

| Qué encuentra | Qué hace |
|---|---|
| Una frase en primera persona, o con la empresa de sujeto, que habla de lo que ya es, tiene o ha hecho (certificación, experiencia, años, clientes, equipo, medios) | La cambia por un hueco, lleve cita o no: el pliego no puede acreditarla. «Nuestros técnicos», «nuestra plataforma» y lo parecido, con un verbo que no sea futuro, también cuenta. La que dice cómo se hará el trabajo se queda |
| Una norma (ISO, ENS, ITIL…), una certificación o un «partner» | Cambia la frase por un hueco, la diga quien la diga, salvo que la frase entera tenga una de estas tres formas: se exige («el pliego exige la ISO 27001»), sin otra oración detrás; se seguirá en futuro y con cita («aplicaremos las medidas del ENS»); o es un certificado que se emitirá en el trabajo. En la duda, hueco |
| Un hueco que ya trae el dato: una cifra, una norma, una certificación | Deja solo el nombre de lo que falta |
| Una cifra que no está en la página citada con su misma unidad | La cambia por un hueco; si otra página leída dice casi la misma frase con esa cifra, corrige la cita |
| Un nombre propio que no sale en el pliego ni en el anuncio | Lo cambia por un hueco |
| Una web o un correo | Los quita siempre, también dentro de un hueco |
| Un ofrecimiento que no es del pliego: «sin coste», «ampliamos», «renunciamos» | Lo deja y lo avisa: a veces el pliego lo pide, y eso lo decide una persona |
| Una cita a una página que no se le dio | Quita la cita y lo avisa |
| Una frase sobre el pliego sin cita, o que habla de precio | La deja y lo avisa |

Lo quitado queda a la vista como aviso, con su texto.

**No es una defensa contra un pliego que traiga instrucciones para el modelo.** Lo que el
modelo escriba por obedecerlas pasa por esta misma tabla y por ninguna más: si es una
afirmación sobre la empresa, una cifra, un nombre o un enlace, se quita; si es un
compromiso con esas palabras, se avisa; cualquier otra frase llega al borrador. El daño lo
acotan dos cosas: el modelo no recibe nada de la organización y nada se envía solo.

### D. Lo redacta la cola, un apartado por trabajo

Es el job `borrador_memoria` (ADR-028): 202 y sondeo. Cada trabajo redacta un apartado, lo
guarda y, si quedan, encola otro al final: con un solo consumidor, doce apartados seguidos
tendrían parada la cola de todos. Cada apartado se gasta del presupuesto de quien lo pidió,
que se guarda en la fila mientras espera. Si se agota a mitad, lo redactado se queda, lo
pendiente dice por qué y se sigue por ahí. Otro fallo es de ese apartado, no del resto.

## Alternativas descartadas

- **Redactar con los documentos propios.** Es lo que daría un texto más acabado. Pide un
  proveedor con contrato de encargo que no entrene con lo que recibe, cambiar lo que
  prometen la pantalla y el registro de tratamientos, y revisar ADR-040 §C. Es una
  decisión del propietario; la comprobación de §C serviría igual, con esos documentos
  como fuente.
- **Marcar lo dudoso y dejarlo en el texto.** Un aviso al lado de una certificación falsa
  se pasa por alto al copiar; un hueco, no.

## Consecuencias

- La comprobación es léxica: reconoce formas de decir las cosas, no si son verdad. Quita a
  veces una frase correcta y deja pasar una falsa dicha de otro modo («la solidez de la
  empresa garantiza…»), un teléfono que esté en la página citada o un compromiso que no
  use las palabras de §C. Por eso es un borrador que hay que leer entero antes de
  presentarlo, y la pantalla lo dice.
- `pursuit_memoria` no tiene paso franco en la RLS y no es legible con ninguna clave de
  API: la exportación de datos de la cuenta la lleva con la sesión iniciada, y con una
  clave la omite y lo dice en `metadata.json`. Se borra con la organización; la de la
  personal, al borrar la cuenta.
- No se guarda quién corrigió cada apartado. Quién lo pidió, solo mientras está por
  redactar.
