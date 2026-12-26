import math

SPEED_KMPH = 20

LOCALITIES = {
    "Bengaluru": {
        "MG Road": (12.9756, 77.6068),
        "Indiranagar": (12.9719, 77.6412),
        "Koramangala": (12.9352, 77.6245),
        "Jayanagar": (12.9250, 77.5938),
    },
    "Mumbai": {
        "Bandra West": (19.0596, 72.8295),
        "Dadar": (19.0178, 72.8478),
        "Andheri East": (19.1155, 72.8727),
        "Powai": (19.1176, 72.9060),
    },
    "Delhi": {
        "Connaught Place": (28.6315, 77.2167),
        "Karol Bagh": (28.6520, 77.1900),
        "Lajpat Nagar": (28.5677, 77.2433),
    },
    "Hyderabad": {
        "Banjara Hills": (17.4156, 78.4347),
        "Secunderabad": (17.4399, 78.4983),
        "Abids": (17.3930, 78.4740),
    },
    "Chennai": {
        "T Nagar": (13.0418, 80.2341),
        "Anna Nagar": (13.0850, 80.2101),
        "Adyar": (13.0067, 80.2571),
    },
    "Pune": {
        "Shivajinagar": (18.5308, 73.8475),
        "Koregaon Park": (18.5362, 73.8940),
        "Kothrud": (18.5074, 73.8077),
    },
}


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(a))


def eta_minutes(prep_minutes: int, distance_km: float) -> int:
    return prep_minutes + math.ceil(distance_km / SPEED_KMPH * 60)


CENTRES = {
    "Bengaluru": (12.968, 77.5871),
    "Mumbai": (19.059, 72.8782),
    "Delhi": (28.6225, 77.2146),
    "Hyderabad": (17.3892, 78.4804),
    "Chennai": (13.0689, 80.2747),
    "Pune": (18.5116, 73.8745),
}
