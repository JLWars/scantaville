"""Groupes d'activité proposés au scan, avec leur correspondance dans Overture et dans Sirene (NAF rév. 2).

Les cinq premiers groupes sont ceux de la phase 0 ; ils sont cochés par défaut.
"""

GROUPES = {
    "restauration": dict(
        nom="Restauration", secteur_audit="Restauration", defaut=True,
        overture_h0={"food_and_drink"},
        overture_cat=set(),
        naf=["56.10A", "56.10B", "56.10C", "56.30Z"],
    ),
    "beaute": dict(
        nom="Coiffure et beauté", secteur_audit="Coiffure et beauté", defaut=True,
        overture_h0=set(),
        overture_cat={"personal_or_beauty_service", "beauty_salon", "hair_salon", "barber", "nail_salon", "spa",
                      "massage", "tattoo_and_piercing", "esthetician", "beauty_and_spa", "wellness_service",
                      "personal_care_and_beauty_store"},
        naf=["96.02A", "96.02B", "96.04Z"],
    ),
    "batiment": dict(
        nom="Bâtiment et dépannage", secteur_audit="Bâtiment", defaut=True,
        overture_h0=set(),
        overture_cat={"home_service", "building_or_construction_service", "contractor", "electrician", "plumbing",
                      "plumber", "painting", "roofing", "carpenter", "masonry_concrete", "general_contractor",
                      "hvac_services", "locksmith", "glass_and_mirror_sales_service", "flooring_contractor",
                      "technical_service"},
        naf=["43.21A", "43.22A", "43.22B", "43.29A", "43.31Z", "43.32A", "43.32B", "43.33Z", "43.34Z", "43.39Z",
             "43.91A", "43.91B", "43.99A", "43.99B", "43.99C", "41.20A", "41.20B", "80.20Z"],
    ),
    "garages": dict(
        nom="Garages et auto", secteur_audit="Garages", defaut=True,
        overture_h0=set(),
        overture_cat={"automotive_service", "vehicle_dealer", "vehicle_service", "auto_dealer", "automotive_repair",
                      "car_dealer", "tire_shop", "auto_body_shop", "auto_parts_store", "motorcycle_dealer",
                      "motorcycle_repair"},
        naf=["45.20A", "45.20B", "45.11Z", "45.32Z", "45.40Z"],
    ),
    "commerces": dict(
        nom="Commerces de proximité", secteur_audit="Commerces de proximité", defaut=True,
        overture_h0={"shopping"},
        overture_cat=set(),
        naf=["10.71C", "10.71D", "47.11B", "47.11C", "47.11D", "47.21Z", "47.22Z", "47.23Z", "47.24Z", "47.25Z",
             "47.26Z", "47.29Z", "47.76Z", "47.71Z", "47.72A", "47.72B", "47.77Z", "47.78A", "47.78C", "47.75Z",
             "47.62Z", "47.61Z", "47.64Z", "47.65Z", "47.51Z", "47.52A", "47.52B", "47.53Z", "47.54Z", "47.59A",
             "47.59B", "47.63Z", "47.74Z", "47.79Z"],
    ),
    "sante": dict(
        nom="Santé et bien-être", secteur_audit=None, defaut=False,
        overture_h0={"health_care"},
        overture_cat={"gym", "fitness_studio", "yoga_studio", "pilates_studio"},
        naf=["86.21Z", "86.22A", "86.22B", "86.22C", "86.23Z", "86.90D", "86.90E", "86.90F", "93.13Z"],
    ),
    "hebergement": dict(
        nom="Hôtels et hébergement", secteur_audit=None, defaut=False,
        overture_h0={"lodging"},
        overture_cat=set(),
        naf=["55.10Z", "55.20Z", "55.30Z"],
    ),
    "services": dict(
        nom="Services aux particuliers et pros", secteur_audit=None, defaut=False,
        overture_h0=set(),
        overture_cat={"professional_service", "real_estate_service", "event_or_party_service", "design_service",
                      "laundry_service", "animal_or_pet_service", "printing_service", "legal_service",
                      "attorney_or_law_firm", "travel_service", "photographer", "media_service", "rental_service"},
        naf=["68.31Z", "69.10Z", "69.20Z", "71.11Z", "74.10Z", "74.20Z", "79.11Z", "96.01B", "96.09Z", "73.11Z",
             "82.30Z", "75.00Z"],
    ),
}

# Recherches Google Maps par groupe (requêtes « catégorie », limitées à la zone)
REQUETES_GOOGLE = {
    "restauration": ["restaurant", "bar café", "boulangerie pâtisserie salon de thé"],
    "beaute": ["coiffeur barbier", "institut de beauté onglerie", "spa massage"],
    "batiment": ["plombier électricien chauffagiste", "serrurier menuisier vitrier", "entreprise de rénovation peintre maçon"],
    "garages": ["garage automobile", "carrosserie pneus contrôle technique"],
    "commerces": ["boutique magasin", "boucherie fromagerie épicerie fine caviste", "fleuriste opticien bijouterie"],
    "sante": ["kinésithérapeute ostéopathe", "dentiste cabinet médical", "salle de sport yoga"],
    "hebergement": ["hôtel", "chambre d'hôtes location de vacances"],
    "services": ["agence immobilière", "pressing photographe auto-école", "agence de voyage expert-comptable avocat"],
}


def groupe_overture(basic, hierarchy):
    """Renvoie la clé du groupe d'un lieu Overture, ou None."""
    h = list(hierarchy or [])
    h0 = h[0] if h else None
    cands = {c for c in [basic] + h if c}
    # Les groupes définis par catégorie précise passent avant les grandes familles
    for k, g in GROUPES.items():
        if g["overture_cat"] & cands:
            return k
    for k, g in GROUPES.items():
        if h0 in g["overture_h0"]:
            return k
    return None


def groupe_naf(code):
    for k, g in GROUPES.items():
        if code in g["naf"]:
            return k
    return None
