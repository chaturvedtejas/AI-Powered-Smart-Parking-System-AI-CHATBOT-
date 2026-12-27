"""Smart Parking Assistant: find parking nearby and look up parked vehicles."""
import logging
import math
import os
import re
import secrets
from pathlib import Path
from urllib.parse import quote

import cv2
import numpy as np
import pandas as pd
import pytesseract
import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, request, session

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"
PLACES_URL = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
SEARCH_RADII_M = (1000, 2500)
MAX_RESULTS = 5

PLATE = r"[A-Z]{2}\s?\d{1,2}\s?[A-Z]{1,3}\s?\d{1,4}"
NEAR_ME = ("near me", "close to me", "around here", "nearby", "parking here", "in my area", "current location")

CAPABILITIES = (
    "I can help you:\n"
    "1. Find parking near a place (e.g. 'parking near MG Road, Bengaluru')\n"
    "2. Look up a parked vehicle by number plate (e.g. 'TN17LO5986')\n"
    "3. Find parking near you (click 📍 or type 'parking near me')\n"
    "4. Read a number plate from a photo (📷)"
)
GREETINGS = {
    "hi": "Hello! 👋 I'm your parking assistant. How can I help?",
    "hello": "Hi there! 👋 How can I assist with your parking needs?",
    "hey": "Hey! 👋 What can I do for you regarding parking?",
    "help": CAPABILITIES,
    "what can you do": CAPABILITIES,
    "what do you do": CAPABILITIES,
    "your capabilities": CAPABILITIES,
}
NEED_LOCATION = (
    "I need your location to find nearby parking. Click the 📍 button and allow location access, "
    "or type a place (e.g. 'parking near UB City, Bengaluru')."
)
UNKNOWN = "I'm not sure how to help with that. 🤔\n" + CAPABILITIES

app = Flask(__name__, static_folder="public", static_url_path="")
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config.update(MAX_CONTENT_LENGTH=8 * 1024 * 1024, SESSION_COOKIE_SAMESITE="Lax")


class ServiceError(Exception):
    """A problem with a message that is safe to show to the user."""


# --- Vehicle lookup ---------------------------------------------------------

def normalise_plate(text):
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def load_vehicles(path=BASE_DIR / "pldc.csv"):
    vehicles = pd.read_csv(path, encoding="utf-8-sig", keep_default_na=False)
    vehicles["key"] = vehicles["NumberPlate"].map(normalise_plate)
    return vehicles.set_index("key")


vehicles = load_vehicles()


def lookup_vehicle(plate):
    key = normalise_plate(plate)
    if key not in vehicles.index:
        return f"No vehicle found with number plate {key}."
    row = vehicles.loc[key]
    if isinstance(row, pd.DataFrame):  # the same vehicle parked more than once
        row = row.sort_values("InTime").iloc[-1]
    paid = f"Yes (₹{float(row['AmountPaid']):.2f})" if row["Paid"] == "Yes" else "No"
    # Owner name and phone number are left out on purpose: anyone can type a plate.
    details = {
        "Vehicle": f"{row['VehicleBrand']} {row['VehicleModel']} ({row['VehicleType']})",
        "Color": row["VehicleColor"],
        "Slot": row["SlotNumber"],
        "Entry": f"{row['InTime']} via {row['EntryGate']}",
        "Exit": f"{row['OutTime']} via {row['ExitGate']}" if row["OutTime"] else "Still parked",
        "Paid": paid,
    }
    return {
        "type": "vehicle_details",
        "title": f"Vehicle details for {key}:",
        "details": [{"label": label, "value": str(value)} for label, value in details.items()],
    }


# --- Parking search ---------------------------------------------------------

def call_google(url, params):
    """Call a Google Maps endpoint and return its results (possibly empty)."""
    if not GOOGLE_API_KEY:
        raise ServiceError("Parking search is not set up on this server (GOOGLE_API_KEY is missing).")
    try:
        response = requests.get(url, params={**params, "key": GOOGLE_API_KEY}, timeout=10)
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as error:
        # The exception text contains the request URL, and so the API key. Log only its type.
        logger.error("Google Maps request failed: %s", type(error).__name__)
        raise ServiceError("Sorry, I couldn't reach the map service. Please try again.") from None
    status = data.get("status")
    if status not in ("OK", "ZERO_RESULTS"):
        logger.error("Google Maps returned %s: %s", status, data.get("error_message", ""))
        raise ServiceError("Sorry, the map service refused the request. Please try again later.")
    return data.get("results", [])


def haversine_distance(lat1, lon1, lat2, lon2):
    """Distance between two points in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(a))


def describe_place(place, lat, lon):
    where = place["geometry"]["location"]
    metres = haversine_distance(lat, lon, where["lat"], where["lng"])
    open_now = place.get("opening_hours", {}).get("open_now")
    rating, reviews = place.get("rating"), place.get("user_ratings_total")
    return {
        "name": place.get("name", "Unknown parking"),
        "address": place.get("vicinity", "Address not available"),
        "distance_meters": metres,
        "distance_str": f"{metres:.0f} m" if metres < 1000 else f"{metres / 1000:.1f} km",
        "rating": f"{rating}/5 ({reviews} reviews)" if rating and reviews else "N/A",
        "status": {True: "Open", False: "Closed"}.get(open_now, "Hours unknown"),
        "google_maps_url": (f"https://www.google.com/maps/search/?api=1&query={where['lat']},{where['lng']}"
                            f"&query_place_id={quote(place.get('place_id', ''))}"),
    }


def find_parking(lat, lon, label):
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ServiceError("Those coordinates are not valid. Please type a place name instead.")
    for radius in SEARCH_RADII_M:
        results = call_google(PLACES_URL, {"location": f"{lat},{lon}", "radius": radius, "type": "parking"})
        if results:
            places = sorted((describe_place(p, lat, lon) for p in results), key=lambda p: p["distance_meters"])
            return {"type": "parking_list", "title": f"Parking near {label}:", "places": places[:MAX_RESULTS]}
    return f"Sorry, I couldn't find parking within {SEARCH_RADII_M[-1] / 1000:g} km of {label}."


def find_parking_by_name(name):
    results = call_google(GEOCODE_URL, {"address": name})
    if not results:
        raise ServiceError(f"Sorry, I couldn't find a place called '{name}'.")
    where = results[0]["geometry"]["location"]
    return find_parking(where["lat"], where["lng"], results[0].get("formatted_address", name))


# --- Understanding the message ----------------------------------------------

def understand(message, expecting_place=False):
    """Turn a message into (intent, value)."""
    text = re.sub(r"\s+", " ", message.strip())
    lower = text.lower().rstrip("?!. ")
    if lower in GREETINGS:
        return "greeting", GREETINGS[lower]
    if any(phrase in lower for phrase in NEAR_ME):
        return "near_me", None
    match = re.search(r"\bpark(?:ing)?\b(?:\s+\w+)?\s+(?:near|at|in|around|for)\s+(.+)", lower)
    if match:
        return "place", text[match.start(1):match.end(1)]
    plate = re.search(rf"\b{PLATE}\b", text.upper())
    if plate:
        return "vehicle", plate.group()
    if re.search(r"\bpark(ing)?\b", lower):
        place = re.sub(r"\b(parking|park|find|search|show|me|for|near|at|in|the|a)\b", " ", text, flags=re.IGNORECASE)
        place = re.sub(r"\s+", " ", place).strip(" ?!.,")
        return ("place", place) if len(place) > 2 else ("ask_place", None)
    if expecting_place and len(lower) > 2:
        return "place", text
    return "unknown", None


def parse_coordinates(form):
    try:
        return float(form["latitude"]), float(form["longitude"])
    except (KeyError, ValueError):
        return None


def answer(intent, value, coordinates):
    if intent == "greeting":
        return value
    if intent == "vehicle":
        return lookup_vehicle(value)
    if intent == "place":
        return find_parking_by_name(value)
    if intent == "near_me":
        return find_parking(*coordinates, "your location") if coordinates else NEED_LOCATION
    if intent == "ask_place":
        return "Which place should I search near? For example: MG Road, Bengaluru."
    return UNKNOWN


# --- Reading a plate from a photo -------------------------------------------

# This detector ships with OpenCV 4. It was trained on Russian plates, so Indian
# plates are sometimes missed; the whole picture is then tried as a fallback.
plate_detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_russian_plate_number.xml")


TO_LETTER = str.maketrans("01258", "OIZSB")
TO_DIGIT = str.maketrans("OIZSB", "01258")


def clean_plate_text(text):
    """Fix common OCR mix-ups (O/0, S/5...) using the usual layout: AA 00 A-AAA 0000."""
    text = normalise_plate(text)
    if not re.fullmatch(PLATE, text) and 9 <= len(text) <= 11:
        text = (text[:2].translate(TO_LETTER) + text[2:4].translate(TO_DIGIT)
                + text[4:-4].translate(TO_LETTER) + text[-4:].translate(TO_DIGIT))
    return text if re.fullmatch(PLATE, text) else None


def read_plate(image_bytes):
    """Return the first valid number plate found in the picture, or None."""
    data = np.frombuffer(image_bytes, np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE) if data.size else None
    if image is None:
        raise ServiceError("That file is not an image I can read.")
    boxes = plate_detector.detectMultiScale(image, 1.1, 4)
    for area in [image[y:y + h, x:x + w] for x, y, w, h in boxes] + [image]:
        scale = max(1.0, 100 / area.shape[0])
        area = cv2.resize(area, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        try:
            text = pytesseract.image_to_string(area, config="--psm 7", timeout=10)
        except pytesseract.TesseractNotFoundError:
            raise ServiceError("Reading plates needs Tesseract OCR, which is not installed on this server.") from None
        except RuntimeError:  # OCR timed out
            continue
        plate = clean_plate_text(text)
        if plate:
            return plate
    return None


# --- Routes -----------------------------------------------------------------

@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/health")
def health():
    return jsonify(status="ok", vehicles=len(vehicles), parking_search=bool(GOOGLE_API_KEY))


@app.post("/query")
def query():
    message = request.form.get("user_input", "").strip()[:300]
    if not message:
        return jsonify(response="Please type a question."), 400
    # The previous intent is kept in this visitor's own cookie, never shared.
    intent, value = understand(message, expecting_place=session.get("expecting_place", False))
    session["expecting_place"] = intent in ("place", "ask_place", "near_me")
    logger.info("Query intent: %s", intent)
    try:
        return jsonify(response=answer(intent, value, parse_coordinates(request.form)))
    except ServiceError as error:
        return jsonify(response=str(error))


@app.post("/process_image")
def process_image():
    upload = request.files.get("image")
    if upload is None:
        return jsonify(response="No image uploaded."), 400
    try:
        plate = read_plate(upload.read())
    except ServiceError as error:
        return jsonify(response=str(error)), 422
    if plate is None:
        return jsonify(response="I couldn't read a number plate in that picture. Try a closer, straight-on photo.")
    result = lookup_vehicle(plate)
    if isinstance(result, dict):
        result["title"] = f"Read {plate} from your photo:"
    return jsonify(response=result)


@app.errorhandler(413)
def too_large(_error):
    return jsonify(response="That image is too large (8 MB at most)."), 413


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "3000")))
