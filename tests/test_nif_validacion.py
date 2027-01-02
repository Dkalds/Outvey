"""Validación de NIF español con letra de control.

Los valores válidos están **calculados** con las reglas oficiales (DNI/NIE: letra =
tabla[n % 23]; CIF: Orden EHA/451/2008), no copiados de personas reales.
"""

from __future__ import annotations

import pytest

from services.normalization import (
    clasificar_nif,
    nif_de_relleno,
    nif_espanol_malformado,
    normalize_nif,
)
from shared.normalization import es_sociedad, sin_nif


@pytest.mark.parametrize(
    ("valor", "tipo", "malformado"),
    [
        ("12345678Z", "dni", False),  # pragma: allowlist secret
        ("00000000T", "dni", False),  # pragma: allowlist secret
        ("99999999R", "dni", False),  # pragma: allowlist secret
        ("12.345.678-Z", "dni", False),  # con separadores  # pragma: allowlist secret
        ("12345678z", "dni", False),  # minúscula  # pragma: allowlist secret
        ("X1234567L", "nie", False),  # pragma: allowlist secret
        ("Y7654321G", "nie", False),  # pragma: allowlist secret
        ("Z0000001Y", "nie", False),  # pragma: allowlist secret
        ("B12345674", "cif", False),  # B: control dígito  # pragma: allowlist secret
        ("A58431057", "cif", False),  # pragma: allowlist secret
        ("A00000000", "cif", False),  # pragma: allowlist secret
        ("Q2826000H", "cif", False),  # Q: control letra  # pragma: allowlist secret
        ("S2826000H", "cif", False),  # pragma: allowlist secret
        ("P2800000H", "cif", False),  # pragma: allowlist secret
        ("N0012345E", "cif", False),  # pragma: allowlist secret
        ("W8765432C", "cif", False),  # pragma: allowlist secret
        ("G12345674", "cif", False),  # G admite los dos  # pragma: allowlist secret
        ("G1234567D", "cif", False),  # pragma: allowlist secret
        ("b-12.345.674", "cif", False),  # con separadores  # pragma: allowlist secret
        ("12345678A", "invalido", True),  # letra de DNI  # pragma: allowlist secret
        ("X1234567A", "invalido", True),  # letra de NIE  # pragma: allowlist secret
        ("B12345678", "invalido", True),  # control de CIF  # pragma: allowlist secret
        ("B1234567D", "invalido", True),  # B exige dígito  # pragma: allowlist secret
        ("Q28260008", "invalido", True),  # Q exige letra  # pragma: allowlist secret
        ("A5843105G", "invalido", True),  # A exige dígito  # pragma: allowlist secret
        # Un id extranjero no es un NIF, pero tampoco una errata: se conserva opaco.
        ("ESB12345674", "extranjero", False),  # IVA con país  # pragma: allowlist secret
        ("DE123456789", "extranjero", False),  # pragma: allowlist secret
        ("FR12345678901", "extranjero", False),  # pragma: allowlist secret
        ("1234567", "extranjero", False),  # corto para cualquier forma española
        ("ABCDEFGHI", "extranjero", False),
    ],
)
def test_clasificar_nif(valor: str, tipo: str, malformado: bool) -> None:
    assert clasificar_nif(valor) == tipo
    assert nif_espanol_malformado(valor) is malformado


@pytest.mark.parametrize("valor", [None, "", "   ", "-.-"])
def test_vacio_es_invalido_pero_no_malformado(valor: str | None) -> None:
    assert normalize_nif(valor) is None
    assert clasificar_nif(valor) == "invalido"
    assert not nif_espanol_malformado(valor)


# Los valores de relleno son los medidos en adjudicaciones.
@pytest.mark.parametrize(
    ("valor", "relleno"),
    [
        ("0", True),
        ("000000000", True),
        ("999999999", True),
        ("N/A", True),
        ("n/a", True),
        ("NULL", True),
        ("*****0413**", True),
        ("B12****74", True),
        (None, False),
        ("", False),
        ("-", False),  # ya lo vacía normalize_nif
        ("12345678Z", False),  # pragma: allowlist secret
        ("00000000T", False),  # DNI con letra válida  # pragma: allowlist secret
        ("B12345674", False),  # pragma: allowlist secret
        ("SE556677889901", False),  # pragma: allowlist secret
        ("1000000", False),
    ],
)
def test_relleno_y_enmascarado_no_identifican_a_nadie(valor: str | None, relleno: bool) -> None:
    assert nif_de_relleno(valor) is relleno


@pytest.mark.parametrize(
    ("escrito", "limpio"),
    [
        ("María Ejemplo 12345678Z", "María Ejemplo"),  # pragma: allowlist secret
        ("María Ejemplo - 12.345.678-Z", "María Ejemplo"),
        ("María Ejemplo 1.234.567-L", "María Ejemplo"),
        ("12345678 Z María Ejemplo", "María Ejemplo"),
        ("María Ejemplo (NIF: 12345678z)", "María Ejemplo"),  # pragma: allowlist secret
        ("María Ejemplo, con D.N.I. nº 12.345.678 - Z", "María Ejemplo"),
        ("María Ejemplo, N.I.E. X-1.234.567-L", "María Ejemplo"),
        ("Alfa Sistemas, S.L. (B12345674)", "Alfa Sistemas, S.L."),  # pragma: allowlist secret
        ("Alfa Sistemas, S.L. CIF B-12.345.674", "Alfa Sistemas, S.L."),
        ("Ayto. de Ejemplo ESP2800000H", "Ayto. de Ejemplo"),  # pragma: allowlist secret
        # Los socios de una UTE siguen separados.
        ("UTE Alfa B12345674 - Beta (A58431057)", "UTE Alfa - Beta"),  # pragma: allowlist secret
        ("B12345674", ""),  # pragma: allowlist secret
        # Nada de esto es un NIF, y el nombre queda igual.
        ("Transportes 2000, S.L.", "Transportes 2000, S.L."),
        ("A-7 Obras (Grupo A)", "A-7 Obras (Grupo A)"),
        (
            "Alfa 1.234.567 y Beta 12.345.678 a la baja",
            "Alfa 1.234.567 y Beta 12.345.678 a la baja",
        ),
        ("-Alfa-", "-Alfa-"),
    ],
)
def test_sin_nif_deja_solo_el_nombre(escrito: str, limpio: str) -> None:
    assert sin_nif(escrito) == limpio


@pytest.mark.parametrize(
    ("nombre", "nif", "sociedad"),
    [
        # Una comunidad de bienes o una sociedad civil se llama como sus miembros.
        ("JUAN PEREZ Y ANA RUIZ CB", "E12345674", False),
        ("JUAN PEREZ Y ANA RUIZ", "ESE12345674", False),
        ("ANA RUIZ", "J12345674", False),
        ("ANA RUIZ SCP", "J12345674", False),
        ("ANA RUIZ Y CIA SRC", "C12345674", False),
        ("JUAN PEREZ Y ANA RUIZ S.C.", None, False),
        ("JUAN PEREZ Y ANA RUIZ, C.B.", None, False),
        ("Juan Pérez y Ana Ruiz, Sociedad Civil Particular", "***1234**", False),
        # También las hay con CIF de letra G, y entonces lo dice el nombre.
        ("PEREZ Y RUIZ COMUNIDAD DE BIENES", "G12345674", False),
        ("PEREZ Y RUIZ, C.B.", "G12345674", False),
        ("PEREZ Y RUIZ S.C.P.", "G12345674", False),
        ("Comunidad de Bienes Pérez y Ruiz", "G12345674", False),
        ("C.B. PEREZ RUIZ", "G12345674", False),
        ("Sociedad Civil Pérez y Ruiz", "G12345674", False),
        ("HEREDEROS DE ANA RUIZ LOPEZ", "G12345674", False),
        ("HDROS. DE ANA RUIZ LOPEZ", "G12345674", False),
        ("HERENCIA YACENTE ANA RUIZ LOPEZ", "G12345674", False),
        # Con A, B o F es una S.A., una S.L. o una cooperativa, diga lo que diga el nombre.
        ("CONSULTORIA S.C.", "B12345674", True),
        ("S.C. del Campo Acme", "F12345674", True),
        ("HEREDEROS DE RUIZ SL", "B12345674", True),
        # Salvo que junto a la del CIF vaya alguien más.
        ("ANA RUIZ / ACME SL", "B12345674", False),
        ("ACME, S.L. - Ana Ruiz López", "B12345674", False),
        ("ANA RUIZ; ACME COOP", "F12345674", False),
        ("Ana Ruiz + ACME S.A.", "A58431057", False),
        ("ACME, S.L (ANA R. LOPEZ)", "B12345674", False),
        ("ACME, S.L. (GRUPO BETA HOLDING)", "B12345674", True),
        ("ACME, S.L. / BETA S.A.", "B12345674", True),
        ("ACME SERVICIOS; S.L.", "B12345674", True),
        ("Técnicos Inventados S.A.U. \u2013 TEINSA", "A58431057", True),
        ("PROYECTOS Y SERVICIOS, OBRAS & T-SISTEMAS S.L.", "B12345674", True),
        # «Sá», «Sas», «Sau» y «Ute» también son de persona, y un NIF extranjero no lo aclara.
        ("JOSE DE SA", "***1234**", False),
        ("José de Sá", None, False),
        ("José Sá", "PT123456789", False),
        ("SOPRA SA", "FR12345678901", False),
        ("NARCIS SAU", "12345678", False),
        ("SCHMIDT, UTE", "0", False),
        ("SCHMIDT UTE", "DE123456789", False),  # pragma: allowlist secret
        ("SCHMIDT U.T.E.", None, False),
        # El CIF con el control mal tampoco, sin puntos.
        ("ACME SA", "A58431050", False),
        ("ANA RUIZ S.L.", "12345678Z", False),
        ("ACME SA", "A58431057", True),
        ("ACME S.A.", "***1234**", True),
        ("ACME S.A.", "A58431050", True),
        ("ACME SL", "***1234**", True),
        ("Amazon EU SARL", "LU20260743", True),
        # Una UTE lo es si todos sus miembros llevan su forma.
        ("UTE JUAN PEREZ GARCIA - ANA RUIZ LOPEZ", None, False),
        ("UTE JUAN PEREZ GARCIA - ANA RUIZ LOPEZ", "U67792143", False),
        ("UTE JUAN PEREZ GARCIA - ANA RUIZ LOPEZ", "B12345674", False),
        ("JUAN PEREZ GARCIA - ANA RUIZ LOPEZ", "U67792143", False),
        ("UTE JUAN PEREZ-ACME SL", "U67792143", False),
        ("UTE ACME SL, JUAN PEREZ GARCIA", "U67792143", False),
        ("UTE JOAN PEREZ I ACME SL", "U67792143", False),
        ("UTE ACME S.L. - BETA S.A. (ANA RUIZ LOPEZ)", "U67792143", False),
        ("UTE", "U67792143", False),
        ("UNION TEMPORAL DE EMPRESAS ANA RUIZ LOPEZ - ACME SL", None, False),
        ("Unión Temporal de Empresas Ana Ruiz López - ACME SL", "B12345674", False),
        ("ANA RUIZ LOPEZ - ACME SL, UNION TEMPORAL", "U67792143", False),
        ("Unión Temporal de Empresas ACME SL - BETA, S.A.", None, True),
        ("ACME S.L. - BETA S.L. UNION TEMPORAL DE EMPRESAS", "U67792143", True),
        # Acabar en forma societaria no basta si nombra a alguien más.
        ("ANA RUIZ LOPEZ Y ACME SL", None, False),
        ("ANA RUIZ LOPEZ, ACME SL", "***1234**", False),
        ("ANA RUIZ LOPEZ,ACME SL", "***1234**", False),
        ("ANA RUIZ LOPEZ / ACME SL", None, False),
        ("ANA RUIZ LOPEZ-ACME, S.L.", None, False),
        ("ACME SL, ANA RUIZ LOPEZ", None, False),
        ("PÉREZ Y RUIZ SL", None, False),
        ("ACME SL Y BETA, S.A.", None, True),
        ("ANA RUIZ LOPEZ, EN REPRESENTACION DE ACME S.L.", "***1234**", False),
        ("Ana Ruiz López en representación de ACME S.L.", None, False),
        ("ANA RUIZ LOPEZ EN NOMBRE DE ACME SL", "B12345674", False),
        ("ACME SL representada por Ana Ruiz López", "B12345674", False),
        ("ANA RUIZ LOPEZ Y COMPAÑIA", None, False),
        ("UTE ACME, S.L. - BETA, S.A.", "U67792143", True),
        ("UTE ACME S.L. - BETA S.L.U.", None, True),
        ("ACME S.L. - BETA S.L.U.", "U67792143", True),
        ("UTECO SL", None, True),
        ("ACME, S.A.U.", None, True),
        ("ACME S. COOP.", None, True),
        ("ACME SCCL", "***1234**", True),
        ("Acme GmbH", None, True),
        ("Acme, B.V.", None, True),
        ("Acme, A/S", None, True),
        ("Asociación Acme", "G12345674", True),
        ("Ana Ruiz", None, False),
        (None, None, False),
    ],
)
def test_es_sociedad_ante_la_duda_no(nombre: str | None, nif: str | None, sociedad: bool) -> None:
    assert es_sociedad(nombre, nif) is sociedad
