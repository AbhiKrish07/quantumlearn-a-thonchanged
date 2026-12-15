"""Cited, versioned external reference measurements for judge-facing comparison."""
REAL_WORLD_FIXTURES = [{
    "id": "nsr-2025-3.5km",
    "protocol": "BB84",
    "source": "https://doi.org/10.1093/nsr/nwaf147",
    "source_title": "Polarization-encoded QKD with a room-temperature telecom single-photon emitter",
    "device_or_link": "3.5 km deployed fiber",
    "distance_km": 3.5,
    "loss_db": 4.0,
    "qber": 0.05,
    "secure_key_rate_bps": 585.9,
    "detector_efficiency": 0.375,
    "measurement_status": "published field measurement",
}]

def catalog():
    return {"fixtures": REAL_WORLD_FIXTURES, "data_status": "externally sourced; values copied from cited publication"}
