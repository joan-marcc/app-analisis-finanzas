"""Plan contable: categorías de partida y reglas de comercios conocidos.

Las categorías se copian a la base de datos la primera vez y desde ahí se editan
en la aplicación. Las reglas son expresiones regulares sobre el nombre del
comercio ya normalizado (minúsculas, sin acentos ni signos).
"""

import re

# (id, padre, nombre, tipo, esencial)
# tipo: ingreso | gasto | traspaso | inversion | pendiente
CATEGORIAS = [
    ("ing", None, "Ingresos", "ingreso", 0),
    ("ing.nomina", "ing", "Nómina", "ingreso", 0),
    ("ing.familia", "ing", "Familia y ayudas", "ingreso", 0),
    ("ing.trabajos", "ing", "Otros trabajos", "ingreso", 0),
    ("ing.ventas", "ing", "Ventas de segunda mano", "ingreso", 0),
    ("ing.hacienda", "ing", "Devolución de Hacienda", "ingreso", 0),
    ("ing.intereses", "ing", "Intereses", "ingreso", 0),
    ("ing.otros", "ing", "Otros ingresos", "ingreso", 0),

    ("com", None, "Comida", "gasto", 0),
    ("com.super", "com", "Supermercado", "gasto", 1),
    ("com.fuera", "com", "Restaurantes y bares", "gasto", 0),
    ("com.caprichos", "com", "Panadería, helados y caprichos", "gasto", 0),

    ("dep", None, "Deporte", "gasto", 0),
    ("dep.cuotas", "dep", "Cuotas y entrenos", "gasto", 0),
    ("dep.material", "dep", "Material deportivo", "gasto", 0),
    ("dep.eventos", "dep", "Competiciones y pistas", "gasto", 0),

    ("sal", None, "Salud", "gasto", 0),
    ("sal.farmacia", "sal", "Farmacia", "gasto", 1),
    ("sal.medico", "sal", "Médicos y tratamientos", "gasto", 1),

    ("veh", None, "Vehículos", "gasto", 0),
    ("veh.gasolina", "veh", "Gasolina", "gasto", 1),
    ("veh.seguro", "veh", "Seguro", "gasto", 1),
    ("veh.taller", "veh", "Taller y neumáticos", "gasto", 1),
    ("veh.parking", "veh", "Parking y peajes", "gasto", 1),
    ("veh.impuestos", "veh", "Impuesto, ITV y multas", "gasto", 1),

    ("tpt", None, "Transporte", "gasto", 0),
    ("tpt.publico", "tpt", "Transporte público", "gasto", 1),
    ("tpt.taxi", "tpt", "Taxi y VTC", "gasto", 0),

    ("via", None, "Viajes", "gasto", 0),
    ("via.trayectos", "via", "Vuelos y trayectos", "gasto", 0),
    ("via.alojamiento", "via", "Alojamiento", "gasto", 0),
    ("via.actividades", "via", "Actividades", "gasto", 0),
    ("via.otros", "via", "Otros gastos de viaje", "gasto", 0),

    ("oci", None, "Ocio y planes", "gasto", 0),
    ("oci.amigos", "oci", "Planes con gente (Bizum)", "gasto", 0),
    ("oci.salidas", "oci", "Salidas y entradas", "gasto", 0),
    ("oci.digital", "oci", "Videojuegos y digital", "gasto", 0),

    ("cpr", None, "Compras", "gasto", 0),
    ("cpr.ropa", "cpr", "Ropa", "gasto", 0),
    ("cpr.tecnologia", "cpr", "Tecnología", "gasto", 0),
    ("cpr.online", "cpr", "Compras online", "gasto", 0),
    ("cpr.hogar", "cpr", "Hogar y bazar", "gasto", 0),

    ("cui", None, "Cuidado personal", "gasto", 0),
    ("cui.peluqueria", "cui", "Peluquería", "gasto", 1),
    ("cui.cosmetica", "cui", "Cosmética y perfumería", "gasto", 0),

    ("sus", None, "Suscripciones", "gasto", 0),
    ("sus.software", "sus", "Software y streaming", "gasto", 0),
    ("sus.telefono", "sus", "Teléfono e internet", "gasto", 1),

    ("viv", None, "Vivienda", "gasto", 0),
    ("viv.alquiler", "viv", "Alquiler o hipoteca", "gasto", 1),
    ("viv.suministros", "viv", "Luz, agua y gas", "gasto", 1),

    ("edu", None, "Formación", "gasto", 0),
    ("edu.universidad", "edu", "Universidad", "gasto", 1),
    ("edu.cursos", "edu", "Cursos y libros", "gasto", 0),

    ("imp", None, "Impuestos y comisiones", "gasto", 0),
    ("imp.tasas", "imp", "Impuestos y tasas", "gasto", 1),
    ("imp.banco", "imp", "Comisiones bancarias", "gasto", 0),

    ("efe", None, "Efectivo", "gasto", 0),
    ("efe.cajero", "efe", "Retirado en cajero", "gasto", 0),

    ("otr", None, "Otros", "gasto", 0),
    ("otr.regalos", "otr", "Regalos y donaciones", "gasto", 0),
    ("otr.varios", "otr", "Varios", "gasto", 0),

    ("sin", None, "Sin clasificar", "gasto", 0),
    ("sin.gasto", "sin", "Comercio sin clasificar", "gasto", 0),

    ("tsp", None, "Traspasos entre cuentas", "traspaso", 0),
    ("tsp.emergencia", "tsp", "Fondo de emergencia", "traspaso", 0),
    ("tsp.anual", "tsp", "Fondo de gastos anuales", "traspaso", 0),
    ("tsp.ahorro", "tsp", "Otros ahorros", "traspaso", 0),
    ("tsp.propias", "tsp", "Entre mis bancos", "traspaso", 0),

    ("inv", None, "Inversiones", "inversion", 0),
    ("inv.acciones", "inv", "Acciones y ETF", "inversion", 0),
    ("inv.cripto", "inv", "Cripto", "inversion", 0),
    ("inv.fondos", "inv", "Fondos indexados", "inversion", 0),
    ("inv.otros", "inv", "Otras inversiones", "inversion", 0),

    ("pen", None, "Por aclarar", "pendiente", 0),
    ("pen.entrada", "pen", "Entrada por aclarar", "pendiente", 0),
]

# Orden importante: gana la primera que coincide.
_REGLAS = [
    # Excepciones: nombres que otra regla más general confundiría
    ("com.super", r"\bla sirena\b"),
    ("com.fuera", r"^(bar|cafe|cafeteria|restaurant|restaurante)\b|\bbon dia\b|\bviena\b|pans (and |i )?company|five guys|tagliatella|honest greens|\budon\b"),
    ("dep.cuotas", r"\bclub (de )?(natacio|natacion|tenis|tennis|padel|esportiu|deportivo|atletic|futbol|escalada)|"
                   r"basic fit|\bdir (diagonal|sabadell|terrassa|campus)|anytime fit"),
    ("edu.cursos", r"llibreri|libreria|casa del llibre|\babacus\b"),
    # EsclatOil es gasolinera, Esclat es supermercado
    ("veh.gasolina", r"benzoil|gasoils?\b|esclatoil|meroil|\bgalp\b|petrocat|low cost fuel|moeve|cepsa|repsol|"
                     r"\bshell\b|\bbp\b|ballenoil|plenoil|petroprix|petronor|gasoliner|benzinera|carburant|\bavia\b"),
    ("com.caprichos", r"\bforn\b|fleca|pastisseria|panaderia|pasteleria|\bbakery\b|gelat|glaces|iogurteria|yogur|"
                      r"llao llao|amorino|jijonenca|heladeria|badulaque|granier|dunkin|xurreria|churreria|\bobrador\b"),
    ("com.super", r"mercadona|caprabo|carrefour|alcampo|\baldi\b|\blidl\b|condis|coviran|eroski|\bvalvi\b|bon ?area|"
                  r"\bconsum\b|\bdia\b|supermerca|coaliment|fruteria|\bproximo\b|\bspar\b|hipercor|lotus s|7 eleven|"
                  r"\besclat\b|ahorramas|el corte ingles super|bon ?preu|\bsorli\b|ametller|veritas"),
    ("com.fuera", r"mcdonald|burger king|\bkfc\b|kebab|pizz|restaurant|\bbar\b|\bcafe\b|cafeteria|taverna|taberna|"
                  r"tasketa|tasca|frankfu|cocktail|sushi|mercato centrale|eurest|goiko|\bvips\b|taco bell|starbucks|"
                  r"glovo|uber eats|just eat|telepizza|bistro|braseria|cerveceria|\bgrill\b"),
    ("dep.material", r"decathlon|top4sport|sprinter|jd sports|\bnike\b|adidas|intersport|forum sport|barrabes"),
    ("dep.eventos", r"playtomic|smoothcomp|\bpadel\b|\bpista\b|inscripci|marat[oh]"),
    ("dep.cuotas", r"jiu jitsu|\bbjj\b|\bjudo\b|gimnas|\bgym\b|crossfit|climb|boulder|bulder|escalada|piscin|fitness"),
    ("sal.farmacia", r"farmaci|\bfarma\b|pharmac"),
    ("sal.medico", r"dentist|dental|clinica|fisio|hospital|optica|psicolog|sanitas|adeslas|quiron"),
    ("cui.cosmetica", r"flaconi|sephora|\bclarel\b|druni|primor|eveandboy|notino|perfumer|rituals"),
    ("cui.peluqueria", r"peluquer|perruquer|barber"),
    ("veh.taller", r"rodi motor|norauto|\bmidas\b|euromaster|feu vert|\btaller|neumatic|pneumatic|autolavado|car wash"),
    ("veh.seguro", r"linea directa|mutua madril|\bmapfre\b|\bgenesis seg|\bverti\b|qualitas|pelayo|\ballianz\b|\baxa\b"),
    ("veh.parking", r"parking|aparcament|aparcamiento|\bindigo\b|\bsaba\b|autoroute|autopista|peaje|peatge|telpark|"
                    r"abertis|bip drive"),
    ("veh.impuestos", r"\bitv\b|\bdgt\b|\btransit\b|trafico|amende|\bmulta"),
    ("tpt.taxi", r"\bgrab\b|\bbolt\b|\buber\b|cabify|freenow|\btaxi"),
    ("tpt.publico", r"transports metropolitans|\btmb\b|\batac\b|\bfgc\b|rodalies|\bemt\b|\bmetro\b|t mobilitat"),
    ("via.trayectos", r"ryanair|vueling|iberia|easyjet|wizz|\brumbo\b|edreams|skyscanner|12go|renfe|\bave\b|ouigo|"
                      r"trenitalia|flixbus|blablacar|\biryo\b|\balsa\b|airlines|airways"),
    ("via.alojamiento", r"agoda|booking|airbnb|\bhostal|hostel|\bhotel|trivago"),
    ("via.actividades", r"getyourguide|civitatis|\bdive\b|diving|snorkel|reserve africaine|\bzoo\b|\bmuse[ou]"),
    ("via.otros", r"1global|airalo|holafly|\bawn\b"),
    ("sus.software", r"\bclaude\b|anthropic|openai|chatgpt|google one|google ai|spotify|netflix|\bhbo\b|disney|icloud|"
                     r"apple com bill|youtube|microsoft|adobe|github|notion|amazon prime|prime video|dropbox"),
    ("sus.telefono", r"movistar|vodafone|\borange\b|\bo2\b|digi (spain|mobil)|\bdigi\b|yoigo|pepephone|simyo|lowi|masmovil"),
    ("oci.digital", r"\bsteam\b|google play|playstation|\bxbox\b|nintendo|epic games|xtr3s|\bgame\b"),
    ("oci.salidas", r"\bglop\b|\bcine\b|cinema|cinesa|yelmo|ticketmaster|bowling|\bfever\b|entradas|discoteca|"
                    r"dice fm|\bclub\b|razzmatazz|teatr"),
    ("cpr.tecnologia", r"outlet pc|pccomponentes|mediamarkt|media markt|\bfnac\b|apple store|coolmod"),
    ("cpr.ropa", r"uniqlo|\bzara\b|bershka|pull ?(and|&)? ?bear|\bmango\b|\bh ?m\b|\bc a\b|\bpepco\b|primark|shein|springfield|"
                 r"stradivarius|levis"),
    ("cpr.online", r"amazon|aliexpress|alipay|\bebay\b|\btemu\b|tiktok|wallapop|vinted|rakuten|miravia"),
    ("cpr.hogar", r"\bbazar\b|flying tiger|\bikea\b|leroy|mr d i y|ferreteria|zara home|conforama|\bjysk\b"),
    ("viv.suministros", r"endesa|iberdrola|naturgy|aigues|holaluz|octopus energy|totalenergies"),
    ("edu.universidad", r"universi|\bupc\b|\buab\b|\bub\b|\buoc\b|\buned\b"),
    ("edu.cursos", r"udemy|coursera|domestika|casa del libro"),
    ("imp.tasas", r"organisme tributari|agencia tributaria|tributari[ao]|ajuntament|ayuntamiento|diputaci"),
    ("imp.banco", r"plan fee|plan termination|comision"),
    ("inv.fondos", r"myinvestor|indexa capital|finizens"),
    ("inv.acciones", r"trade republic|\bdegiro\b|interactive brokers|scalable capital"),
    ("inv.cripto", r"\bbinance\b|\bkraken\b|\bbit2me\b|coinbase"),
    ("otr.varios", r"\bestanc"),
]
REGLAS = [(cat, re.compile(patron)) for cat, patron in _REGLAS]


def categoria_por_nombre(clave):
    """Categoría de un comercio conocido, o None."""
    for cat, patron in REGLAS:
        if patron.search(clave):
            return cat
    return None
