"""Canonical club names. Source files rename clubs between seasons ("Arsenal", "Arsenal FC").

Unknown names pass through ``canonical_team`` unchanged, so a newly promoted club is loaded under the
name in the file and can be given an alias here later.
"""

from __future__ import annotations

_CLUBS: dict[str, dict[str, tuple[str, ...]]] = {
    "England": {
        "Arsenal": ("Arsenal FC",), "Aston Villa": ("Aston Villa FC",), "Birmingham City": (), "Blackburn Rovers": (),
        "Blackpool": ("Blackpool FC",), "Bolton Wanderers": (), "Bournemouth": ("AFC Bournemouth",),
        "Brentford": ("Brentford FC",), "Brighton": ("Brighton & Hove Albion", "Brighton & Hove Albion FC"),
        "Burnley": ("Burnley FC",), "Cardiff City": (), "Chelsea": ("Chelsea FC",), "Coventry City": ("Coventry City FC",),
        "Crystal Palace": ("Crystal Palace FC",), "Everton": ("Everton FC",), "Fulham": ("Fulham FC",),
        "Huddersfield Town": (), "Hull City": ("Hull City AFC",), "Ipswich Town": ("Ipswich Town FC",),
        "Leeds United": ("Leeds United FC",), "Leicester City": ("Leicester City FC", "Leicester"),
        "Liverpool": ("Liverpool FC",), "Luton Town": ("Luton Town FC",),
        "Manchester City": ("Manchester City FC", "Man City"), "Manchester United": ("Manchester United FC", "Man United"),
        "Middlesbrough": ("Middlesbrough FC",), "Newcastle United": ("Newcastle United FC", "Newcastle"),
        "Norwich City": ("Norwich City FC", "Norwich"), "Nottingham Forest": ("Nottingham Forest FC", "Nott'm Forest"),
        "Queens Park Rangers": ("QPR",), "Reading": ("Reading FC",), "Sheffield United": ("Sheffield United FC",),
        "Southampton": ("Southampton FC",), "Stoke City": ("Stoke",), "Sunderland": ("Sunderland AFC",),
        "Swansea City": ("Swansea",), "Tottenham Hotspur": ("Tottenham Hotspur FC", "Tottenham", "Spurs"),
        "Watford": ("Watford FC",), "West Bromwich Albion": ("West Bromwich Albion FC", "West Brom"),
        "West Ham United": ("West Ham United FC", "West Ham"), "Wigan Athletic": (),
        "Wolverhampton Wanderers": ("Wolverhampton Wanderers FC", "Wolves"),
    },
    "Spain": {
        "Athletic Club": ("Ath Bilbao",), "Atlético Madrid": ("Club Atlético de Madrid", "Ath Madrid"),
        "Osasuna": ("CA Osasuna",), "Alavés": ("CD Alavés", "Deportivo Alavés"), "Leganés": ("CD Leganés",),
        "Cádiz": ("Cádiz CF",), "Córdoba": ("Córdoba CF",),
        "Deportivo La Coruña": ("RC Deportivo La Coruña",), "Elche": ("Elche CF",),
        "Espanyol": ("Espanyol Barcelona", "RCD Espanyol de Barcelona"), "Barcelona": ("FC Barcelona",),
        "Getafe": ("Getafe CF",), "Girona": ("Girona FC",), "Granada": ("Granada CF",), "Levante": ("Levante UD",),
        "Málaga": ("Málaga CF", "Malaga"), "Celta Vigo": ("RC Celta", "RC Celta de Vigo", "Celta"),
        "Mallorca": ("RCD Mallorca",), "Rayo Vallecano": ("Rayo Vallecano de Madrid", "Vallecano"),
        "Real Betis": ("Real Betis Balompié", "Betis"), "Real Madrid": ("Real Madrid CF",), "Real Oviedo": (),
        "Racing Santander": ("Real Racing Club de Santander",),
        "Real Sociedad": ("Real Sociedad de Fútbol", "Sociedad"), "Real Valladolid": ("Real Valladolid CF", "Valladolid"),
        "Real Zaragoza": ("Zaragoza",), "Eibar": ("SD Eibar",), "Huesca": ("SD Huesca",), "Sevilla": ("Sevilla FC",),
        "Sporting Gijón": ("Sp Gijon",), "Almería": ("UD Almería",), "Las Palmas": ("UD Las Palmas",),
        "Valencia": ("Valencia CF",), "Villarreal": ("Villarreal CF",),
    },
    "Italy": {
        "Cesena": ("AC Cesena",), "AC Milan": ("Milan",), "Monza": ("AC Monza",), "Pisa": ("AC Pisa 1909",),
        "Fiorentina": ("ACF Fiorentina",), "Livorno": ("AS Livorno",), "Roma": ("AS Roma",), "Atalanta": ("Atalanta BC",),
        "Benevento": ("Benevento Calcio",), "Bologna": ("Bologna FC", "Bologna FC 1909"), "Brescia": ("Brescia Calcio",),
        "Cagliari": ("Cagliari Calcio",), "Catania": ("Calcio Catania",), "Carpi": ("Carpi FC",),
        "Chievo Verona": ("Chievo",), "Como": ("Como 1907",), "Pescara": ("Delfino Pescara",), "Empoli": ("Empoli FC",),
        "Crotone": ("FC Crotone",), "Inter": ("FC Internazionale Milano",), "Frosinone": ("Frosinone Calcio",),
        "Genoa": ("Genoa CFC",), "Hellas Verona": ("Hellas Verona FC", "Verona"), "Juventus": ("Juventus FC",),
        "Lazio": ("Lazio Roma", "SS Lazio"), "Parma": ("Parma Calcio 1913", "Parma FC"), "SPAL": ("SPAL 2013 Ferrara",),
        "Napoli": ("SSC Napoli",), "Sampdoria": ("UC Sampdoria",), "Sassuolo": ("Sassuolo Calcio", "US Sassuolo Calcio"),
        "Spezia": ("Spezia Calcio",), "Torino": ("Torino FC",), "Cremonese": ("US Cremonese",), "Lecce": ("US Lecce",),
        "Palermo": ("US Palermo",), "Salernitana": ("US Salernitana 1919",), "Udinese": ("Udinese Calcio",),
        "Venezia": ("Venezia FC",),
    },
    "Germany": {
        "1. FC Heidenheim": ("1. FC Heidenheim 1846", "Heidenheim"), "1. FC Kaiserslautern": (), "1. FC Köln": (),
        "1. FC Nürnberg": (), "Union Berlin": ("1. FC Union Berlin",), "Mainz 05": ("1. FSV Mainz 05",),
        "Hoffenheim": ("1899 Hoffenheim", "TSG 1899 Hoffenheim"), "Arminia Bielefeld": (),
        "Bayer Leverkusen": ("Bayer 04 Leverkusen",), "Bayern München": ("FC Bayern München", "Bayern Munich"),
        "Borussia Mönchengladbach": ("Bor. Mönchengladbach",), "Borussia Dortmund": ("Dortmund",),
        "Eintracht Braunschweig": (), "Eintracht Frankfurt": (), "Augsburg": ("FC Augsburg",),
        "Ingolstadt": ("FC Ingolstadt 04",), "Schalke 04": ("FC Schalke 04",), "St. Pauli": ("FC St. Pauli", "FC St. Pauli 1910"),
        "Fortuna Düsseldorf": (), "Hamburger SV": (), "Hannover 96": (), "Hertha BSC": (), "Holstein Kiel": (),
        "RB Leipzig": (), "Freiburg": ("SC Freiburg",), "Paderborn": ("SC Paderborn 07",), "Elversberg": ("SV 07 Elversberg",),
        "Darmstadt 98": ("SV Darmstadt 98",), "Werder Bremen": ("SV Werder Bremen",),
        "Greuther Fürth": ("SpVgg Greuther Fürth", "SpVgg Greuther Fürth 1903"), "VfB Stuttgart": ("Stuttgart",),
        "Bochum": ("VfL Bochum 1848",), "Wolfsburg": ("VfL Wolfsburg",),
    },
    "France": {
        "AC Ajaccio": (), "Auxerre": ("AJ Auxerre",), "Monaco": ("AS Monaco", "AS Monaco FC"),
        "Nancy": ("AS Nancy Lorraine",), "Saint-Étienne": ("AS Saint-Étienne",), "Amiens": ("Amiens SC",),
        "Angers": ("Angers SCO",), "Clermont": ("Clermont Foot 63",), "Dijon": ("Dijon FCO",), "Guingamp": ("EA Guingamp",),
        "Troyes": ("ES Troyes AC", "ESTAC Troyes"), "Lorient": ("FC Lorient",), "Metz": ("FC Metz",), "Nantes": ("FC Nantes",),
        "GFC Ajaccio": ("Gazélec FC Ajaccio",), "Bordeaux": ("Girondins Bordeaux",), "Le Havre": ("Le Havre AC",),
        "Le Mans": ("Le Mans FC",), "Lille": ("Lille OSC",), "Montpellier": ("Montpellier HSC",), "Nîmes": ("Nîmes Olympique",),
        "Nice": ("OGC Nice",), "Lyon": ("Olympique Lyonnais",), "Marseille": ("Olympique Marseille", "Olympique de Marseille"),
        "Paris FC": (), "Paris Saint-Germain": ("Paris Saint-Germain FC", "Paris SG"), "Lens": ("RC Lens", "Racing Club de Lens"),
        "Strasbourg": ("RC Strasbourg", "RC Strasbourg Alsace"), "Bastia": ("SC Bastia",), "Caen": ("SM Caen",),
        "Brest": ("Stade Brestois 29",), "Rennes": ("Stade Rennais", "Stade Rennais FC 1901"), "Reims": ("Stade de Reims",),
        "Toulouse": ("Toulouse FC",), "Évian Thonon Gaillard": (),
    },
}

ALIASES: dict[tuple[str, str], str] = {
    (country, alias.casefold()): name
    for country, clubs in _CLUBS.items()
    for name, aliases in clubs.items()
    for alias in (name, *aliases)
}


def canonical_team(country: str, name: str) -> str:
    return ALIASES.get((country, name.strip().casefold()), name.strip())
