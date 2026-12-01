"""Shared helpers and payloads for DeviceMetric integration tests.

Request bodies are genuine FHIR R4 DeviceMetric JSON (camelCase, nested datatypes), and every
response is FHIR R4 too."""

from tests.integration.media.support import create_media, media_body
from tests.integration.observation.support import create_observation, observation_body
from tests.integration.patient.support import create_patient

__all__ = [
    "API",
    "BASE",
    "METRIC_IDS",
    "concept",
    "create_device",
    "create_media",
    "create_metric",
    "create_observation",
    "create_patient",
    "full_body",
    "media_body",
    "metric_body",
    "observation_body",
]

BASE = "/api/fhir/v1/device-metrics"
API = "/api/fhir/v1"

METRIC_IDS = "https://fhir-server.dev/fhir/identifier-system/device-metric"
V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"


def concept(system: str, code: str, display: str | None = None) -> dict:
    return {
        "coding": [
            {
                "system": system,
                "code": code,
                **({"display": display} if display else {}),
            }
        ]
    }


def metric_body(**extra) -> dict:
    """A valid minimal DeviceMetric: R4 requires `type` and `category`."""
    return {
        "resourceType": "DeviceMetric",
        "type": {"text": "Heart rate"},
        "category": "measurement",
        **extra,
    }


def full_body(ids: dict) -> dict:
    """Every R4 element, including the ones no search parameter reads; they must round-trip.
    `ids` maps source / parent to Device public ids."""
    return metric_body(
        identifier=[
            {"system": METRIC_IDS, "value": "DM-1", "type": concept(V2_0203, "PLAC")}
        ],
        type=concept("urn:mdc", "150456", "SpO2"),
        unit=concept("http://unitsofmeasure.org", "%"),
        source={"reference": f"Device/{ids['source']}"},
        parent={"reference": f"Device/{ids['parent']}"},
        operationalStatus="on",
        color="green",
        measurementPeriod={"repeat": {"frequency": 1, "period": 1, "periodUnit": "s"}},
        calibration=[
            {"type": "offset", "state": "calibrated", "time": "2026-01-15T09:30:00Z"}
        ],
    )


async def create_device(client) -> int:
    resp = await client.post(f"{API}/devices/", json={})
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])


async def create_metric(client, body: dict) -> int:
    """Create a device metric and return its public id (int)."""
    resp = await client.post(BASE + "/", json=body)
    assert resp.status_code == 201, resp.text
    return int(resp.json()["id"])
