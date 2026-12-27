import io
import shutil

import cv2
import numpy as np
import pytest
import requests

import server

KNOWN = "TN17LO5986"


@pytest.fixture
def client():
    return server.app.test_client()


def ask(client, text, **extra):
    return client.post("/query", data={"user_input": text, **extra}).get_json()["response"]


class FakeGoogle:
    """Stands in for Google Maps. The first (small) radius finds nothing."""

    def __init__(self):
        self.calls = []

    def __call__(self, url, params, timeout):
        self.calls.append(params)
        results = []
        if "geocode" in url:
            results = [{"geometry": {"location": {"lat": 12.97, "lng": 77.59}}, "formatted_address": "MG Road"}]
        elif params["radius"] > 1000:
            results = [
                {"name": "Far", "geometry": {"location": {"lat": 12.99, "lng": 77.59}}},
                {"name": "Close", "geometry": {"location": {"lat": 12.971, "lng": 77.59}},
                 "opening_hours": {"open_now": False}, "rating": 4.2, "user_ratings_total": 10},
            ]
        response = requests.Response()
        response.status_code = 200
        response.json = lambda: {"status": "OK" if results else "ZERO_RESULTS", "results": results}
        return response


@pytest.fixture
def google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(server, "GOOGLE_API_KEY", "test-key")
    monkeypatch.setattr(server.requests, "get", fake)
    return fake


@pytest.mark.parametrize("text", [KNOWN, "tn17lo5986", "TN 17 LO 5986", f"where is {KNOWN}?"])
def test_known_vehicle_is_found(client, text):
    reply = ask(client, text)
    details = {d["label"]: d["value"] for d in reply["details"]}
    assert details["Vehicle"] == "Mahindra Thar (TwoWheeler)"
    assert details["Slot"] == "K16"


def test_every_vehicle_in_the_file_can_be_looked_up():
    assert all(isinstance(server.lookup_vehicle(p), dict) for p in server.vehicles["NumberPlate"])


def test_owner_details_are_never_returned(client):
    reply = str(ask(client, KNOWN))
    assert "Robert" not in reply and "372" not in reply


def test_unknown_vehicle(client):
    assert ask(client, "ZZ99ZZ9999") == "No vehicle found with number plate ZZ99ZZ9999."


@pytest.mark.parametrize("text,intent,value", [
    ("Hi!", "greeting", None),
    ("parking near me", "near_me", None),
    ("find parking near MG Road, Bengaluru", "place", "MG Road, Bengaluru"),
    ("parking spots in Hyderabad", "place", "Hyderabad"),
    ("Indiranagar parking", "place", "Indiranagar"),
    ("parking", "ask_place", None),
    ("tell me a joke", "unknown", None),
])
def test_understanding(text, intent, value):
    got = server.understand(text)
    assert got[0] == intent
    if value:
        assert got[1] == value


def test_parking_is_sorted_by_distance_and_search_widens(client, google):
    reply = ask(client, "parking near MG Road")
    assert [p["name"] for p in reply["places"]] == ["Close", "Far"]
    assert reply["places"][0]["status"] == "Closed"
    assert [c["radius"] for c in google.calls if "radius" in c] == [1000, 2500]


def test_near_me_uses_browser_location(client, google):
    assert ask(client, "parking near me", latitude="12.97", longitude="77.59")["type"] == "parking_list"
    assert "location" in ask(client, "parking near me")
    assert "not valid" in ask(client, "parking near me", latitude="nan", longitude="999")


def test_follow_up_place_is_remembered_per_visitor(google):
    first, second = server.app.test_client(), server.app.test_client()
    ask(first, "parking")
    assert ask(second, "Cubbon Park Road Bengaluru")["type"] == "parking_list"
    assert "not sure" in ask(second.application.test_client(), "Whitefield Bengaluru")
    assert ask(first, "Whitefield Bengaluru")["type"] == "parking_list"


def test_missing_key_and_network_errors_are_clear(client, monkeypatch, caplog):
    monkeypatch.setattr(server, "GOOGLE_API_KEY", "")
    assert "GOOGLE_API_KEY" in ask(client, "parking near Pune")

    def fail(*args, **kwargs):
        raise requests.ConnectionError("https://maps?key=super-secret")
    monkeypatch.setattr(server, "GOOGLE_API_KEY", "super-secret")
    monkeypatch.setattr(server.requests, "get", fail)
    assert "couldn't reach" in ask(client, "parking near Pune")
    assert "super-secret" not in caplog.text


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract is not installed")
def test_plate_is_read_from_a_picture(client):
    picture = np.full((120, 560), 255, np.uint8)
    cv2.putText(picture, "KA23LU1837", (20, 80), cv2.FONT_HERSHEY_DUPLEX, 2, 0, 4)
    data = cv2.imencode(".png", picture)[1].tobytes()
    reply = client.post("/process_image", data={"image": (io.BytesIO(data), "x.png")}).get_json()["response"]
    assert reply["title"] == "Read KA23LU1837 from your photo:"


@pytest.mark.parametrize("raw,plate", [
    ("TN17L05986\n", "TN17LO5986"), ("KA 23 LU 1837", "KA23LU1837"), ("TN510G9687", "TN51OG9687"),
    ("hello", None), ("", None),
])
def test_ocr_mistakes_are_repaired(raw, plate):
    assert server.clean_plate_text(raw) == plate


@pytest.mark.parametrize("content", [b"", b"not an image"])
def test_bad_upload_is_rejected(client, content):
    reply = client.post("/process_image", data={"image": (io.BytesIO(content), "x.png")})
    assert reply.status_code == 422


def test_empty_requests(client):
    assert client.post("/query", data={}).status_code == 400
    assert client.post("/process_image").status_code == 400


def test_page_and_health(client):
    assert client.get("/").status_code == 200
    assert client.get("/health").get_json()["vehicles"] == 500
    assert client.get("/../server.py").status_code == 404
