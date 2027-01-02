"""De quién depende un organismo: ministerio y sector desde su cadena jerárquica."""

from __future__ import annotations

import pytest

from config.organismos_sector import NOMBRES_POR_SECTOR
from services.organos_adscripcion import SECTORES, ministerio_de, sector_de
from shared.texto import sin_tildes

AGE = ("ADMINISTRACIÓN GENERAL DEL ESTADO", "Sector Público")
DEFENSA = ("Intendencia de las Palmas", "Armada", "Ministerio de Defensa", *AGE)
CSIC = ("Agencia Estatal CSIC", "Ministerio de Ciencia, Innovación y Universidades", *AGE)
LOCAL = ("Ayuntamientos", "ENTIDADES LOCALES", "Sector Público")


@pytest.mark.parametrize(
    ("cadena", "esperado"),
    [
        (DEFENSA, "Ministerio de Defensa"),
        (("RTVE", "SEPI", "Ministerio de Hacienda", "Sector Público"), "Ministerio de Hacienda"),
        (("AEAT", "Ministerio de Hacienda y Función Pública", *AGE), "Ministerio de Hacienda"),
        (("Servicio Canario de la Salud", "Consejería de Sanidad"), None),
        ((), None),
    ],
)
def test_ministerio(cadena: tuple[str, ...], esperado: str | None) -> None:
    assert ministerio_de(cadena) == esperado


@pytest.mark.parametrize(
    ("nombre", "cadena", "actividades", "esperado"),
    [
        ("Intendente de las Palmas", DEFENSA, (2,), "defensa"),
        # Manda el ministerio, aunque el nombre diga sanidad.
        ("Inspección General de Sanidad de la Defensa", DEFENSA, (2,), "defensa"),
        ("Dirección", ("Servicio Canario de la Salud", "Consejería de Sanidad"), (1, 7), "sanidad"),
        ("Institut Català de la Salut", ("Departament de Salut",), (), "sanidad"),
        (
            "Rectorado",
            ("Universidad Miguel Hernández de Elche", "UNIVERSIDADES"),
            (9, 1),
            "educacion",
        ),
        # «Universidades» en el nombre de su ministerio no hace educación al CSIC.
        ("Secretaría General del CSIC", CSIC, (1, 9), None),
        (
            "INSST",
            ("Instituto Nacional de Seguridad y Salud en el Trabajo", "Ministerio de Trabajo"),
            (),
            None,
        ),
        ("Subdirección", ("INGESA", "Ministerio de Sanidad", *AGE), (1, 7), "sanidad"),
        # Municipios que se llaman «Hospital».
        (
            "Alcaldía de Hospital de Órbigo",
            ("Hospital de Órbigo", *LOCAL),
            (1,),
            "administracion_general",
        ),
        (
            "Ajuntament de L'Hospitalet de Llobregat",
            ("Entitats de l'administració local",),
            (),
            "administracion_general",
        ),
        # Lo que el organismo declara gana al nombre compuesto de su consejería.
        (
            "Servicio Extremeño Público de Empleo",
            ("Secretaría General de Empleo", "Consejería de Educación, Ciencia y Empleo"),
            (10,),
            "proteccion_social",
        ),
        (
            "Consejería de Educación",
            ("Junta de Extremadura",),
            (10,),
            "educacion",
        ),
        ("Institut de Recerca", ("Departament de Recerca i Universitats",), (), None),
        ("Consorci Sanitari del Maresme", ("Altres ens",), (), "sanidad"),
        ("Gestió Comarcal Hospitalària, SA", ("Altres ens",), (), "sanidad"),
        # «Servicios generales» acompaña a la actividad de verdad: no la tapa.
        (
            "ADIF",
            ("ADIF", "Ministerio de Transportes y Movilidad Sostenible"),
            (1, 108),
            "transporte",
        ),
        # Salvo en un ayuntamiento, que hace de todo: lo suyo es administración general.
        ("Alcaldía de Ronda", LOCAL, (1, 9), "administracion_general"),
        ("Alcaldía de Ronda", LOCAL, (1, 110, 3, 9, 4, 8, 5, 10, 6, 7), "administracion_general"),
        (
            "Diputació de Girona",
            ("Entitats de l'administració local",),
            (),
            "administracion_general",
        ),
        (
            "Concejalía de Deportes del Ayuntamiento de Zaragoza",
            ("Zaragoza", *LOCAL),
            (1, 8),
            "administracion_general",
        ),
        ("Junta de Gobierno Local", ("Ayuntamiento de Galar",), (), "administracion_general"),
        ("Ajuntament de Sa Pobla", (), (), "administracion_general"),
        ("Aparcaments de la Comarca, S.A.U.", (), (), None),
        # Una sola actividad declarada sigue mandando.
        ("Concejalía de Cultura del Ayuntamiento de Málaga", LOCAL, (8,), "cultura"),
        # Lo que cuelga de un ente local no es el ente.
        ("Serveis Municipals SA", ("Ajuntament de Reus",), (), None),
        ("Gerencia Municipal del Ayuntamiento de Móstoles", LOCAL, (1, 10), None),
        ("Servicios de la Comarca de Pamplona S.A.", (), (), None),
        ("Escuela de Música del Ayuntamiento de Burlada", LOCAL, (1, 9), None),
        # Un área suya sí, aunque lleve «servicios» en el nombre o la gobierne un consejo.
        ("Mancomunidad de Servicios de Uribe Kosta", (), (), "administracion_general"),
        ("Deputación de Lugo", (), (), "administracion_general"),
        ("Presidencia del Consejo Insular de Menorca", (), (), "administracion_general"),
        ("Presidencia del Consejo Insular de Aguas de Tenerife", (), (), "agua"),
        (
            "Concejalía de Turismo y Servicios Sociales del Ayuntamiento de Jaca",
            LOCAL,
            (1, 10),
            "administracion_general",
        ),
        # De la lista revisada, que solo rellena: lo que declara SUMA manda sobre ella.
        ("Dirección General de Ejie, S.A.", (), (), "administracion_general"),
        ("Compras de la Corporación de Radio y Televisión Española", (), (4, 8), "cultura"),
        ("Patronat de Turisme de la Diputació de Tarragona", (), (), "economia"),
        ("SUMA Gestión Tributaria", (), (4,), "economia"),
        ("Sprilur", (), (), None),
        ("Agència per a la Competitivitat de l\u2019Empresa", (), (), "economia"),
        # Con trozos de dos sectores no se elige uno.
        ("Institut Municipal d'Urbanisme i Institut Barcelona Esports", (), (), None),
        ("Metro", ("Metro", *LOCAL), (109,), "transporte"),
        ("Canal", ("Canal", *LOCAL), (110,), "agua"),
        # El servicio que presta se lee en su nombre, declare varias actividades o ninguna.
        ("RENFE-Operadora", ("Ministerio de Transportes",), (108, 4), "transporte"),
        ("Metro de Madrid, S.A.", (), (), "transporte"),
        ("Ferrocarrils de la Generalitat de Catalunya", (), (), "transporte"),
        ("Autoridad Portuaria de Alicante", (), (1,), "transporte"),
        ("Sociedad Estatal Correos y Telégrafos S.A", (), (106, 4), "correos"),
        ("Canal de Isabel II, S.A.", ("Consejería de Medio Ambiente",), (), "agua"),
        ("Aigües de Manresa, SA", ("Entitats de l'administració local",), (), "agua"),
        ("Empresa Municipal de Aguas de Gijón", LOCAL, (5,), "agua"),
        ("Jefatura de Asuntos Económicos de la Guardia Civil", (), (3, 4, 5, 2), "seguridad"),
        # El nombre de quien lleva varias cosas, o de quien las investiga, no lo aclara.
        ("Consejería de Agua, Agricultura y Pesca", (), (1,), "administracion_general"),
        # Enumera municipios, no materias.
        (
            "Mancomunitat Intermunicipal d'Aigües de Garriguella, Vilajuïga, Pau i Palau-saverdera",
            (),
            (),
            "agua",
        ),
        # Lo que declara puede ser otra cosa: así consta la de Almería.
        ("Presidencia de la Autoridad Portuaria de Almería", (), (4,), "transporte"),
        ("Ayuntamiento de Aguas Nuevas", LOCAL, (1, 9), "administracion_general"),
        ("Consorcio de residuos, aguas y servicios", (), (), None),
        ("Institut Català de Recerca de l'Aigua", (), (), None),
        ("Mutua Navarra, Mutua de Accidentes de la Seguridad Social", (), (1, 10, 7), None),
        # Sanidad y educación siguen mandando sobre el servicio.
        ("Transporte Sanitario de Navarra", (), (), "sanidad"),
        ("X", (), (), None),
        ("X", (), (999,), None),
    ],
)
def test_sector(
    nombre: str, cadena: tuple[str, ...], actividades: tuple[int, ...], esperado: str | None
) -> None:
    assert sector_de(nombre, cadena, actividades) == esperado
    assert esperado is None or esperado in SECTORES


def test_la_lista_usa_sectores_que_existen_y_trozos_que_casan() -> None:
    """Un trozo con tilde o mayúscula no casaría nunca, y nadie lo vería."""
    assert set(NOMBRES_POR_SECTOR) <= set(SECTORES)
    for sector, trozos in NOMBRES_POR_SECTOR.items():
        for trozo in trozos:
            assert trozo == sin_tildes(trozo).lower()
            assert sector_de(trozo, (), ()) == sector, trozo
