import pandas as pd
import re
import logging
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import requests
import os
import math
import cv2 # For OpenCV
import pytesseract # For Tesseract OCR
import numpy as np
# import torch # Removed YOLO/Torch

# --- Conversation Memory (Simple Short-Term) ---
# WARNING: This is a basic implementation using global variables.
# It is NOT suitable for multi-user production environments.
last_user_message = ""
last_query_type_attempted = None # Can be 'parking_search', 'vehicle_lookup', 'unrecognized', etc.
# --- End Conversation Memory ---

# --- IMPORTANT: REPLACE WITH YOUR *NEW* AND *SECURED* API KEYS ---
# --- DO NOT USE THE KEYS YOU POSTED PUBLICLY ---
GOOGLE_API_KEY = "AIzaSyBKaIDmw19hse-npxzCdUxnw5qH8wRnM28"
GEMINI_API_KEY = "AIzaSyCNp29EuKmYEEi_cstEP-SMBs5to-etvQw" # Not used in current logic, but kept
# --- --- --- --- --- --- --- --- --- --- --- --- --- --- --- ---

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger(__name__) # Use a specific logger

# Path to the Haar Cascade XML file for number plate detection
# IMPORTANT: You need to download a suitable XML file (e.g., haarcascade_russian_plate_number.xml)
# and place it in a directory accessible to the script.
# You might need to adjust this path.
# A common place to find these is in the OpenCV contrib repository samples.
PLATE_CASCADE_PATH = 'haarcascade_russian_plate_number.xml' # Update this path if needed

# Load the Haar Cascade classifier for number plates
try:
    plate_cascade = cv2.CascadeClassifier(PLATE_CASCADE_PATH)
    if plate_cascade.empty():
        logger.error(f"Could not load Haar cascade classifier from {PLATE_CASCADE_PATH}")
        plate_cascade = None # Ensure it's None if loading failed
    else:
        logger.info(f"Successfully loaded Haar cascade classifier from {PLATE_CASCADE_PATH}")
except Exception as e:
    logger.error(f"Error loading Haar cascade classifier: {str(e)}", exc_info=True)
    plate_cascade = None # Ensure it's None if loading failed

# --- Deep Learning Model Configuration Removed ---
yolov5_model = None

app = Flask(__name__, static_folder='public', static_url_path='')
CORS(app)

# Serve static files
@app.route('/')
def serve_index():
    return send_from_directory('public', 'index.html')

@app.route('/<path:path>')
def serve_static(path):
    return send_from_directory('public', path)

# Load parking location dataset
try:
    df = pd.read_csv('pldc.csv')
    logger.info("Successfully loaded pldc.csv")
except Exception as e:
    logger.error(f"Error loading pldc.csv: {str(e)}")
    df = pd.DataFrame(columns=['Number Plate', 'Owner Name', 'Vehicle Type', 'Color', 'Parking Location', 'Entry Time'])


PLACES_API_URL = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
GEOCODE_API_URL = "https://maps.googleapis.com/maps/api/geocode/json"

def geocode_location(location_name):
    """Geocode a location name to latitude and longitude."""
    if not GOOGLE_API_KEY or "YOUR_NEW_GOOGLE" in GOOGLE_API_KEY:
        logger.error("Google API Key is not configured for geocoding.")
        return None, "API key not configured."

    params = {
        "address": location_name,
        "key": GOOGLE_API_KEY
    }
    logger.info(f"Attempting to geocode: {location_name}")
    try:
        response = requests.get(GEOCODE_API_URL, params=params, timeout=10)
        response.raise_for_status() # Will raise an HTTPError for bad responses (4xx or 5xx)
        data = response.json()

        if data["status"] == "OK" and data.get("results"):
            location_data = data["results"][0]
            coords = location_data["geometry"]["location"]
            formatted_address = location_data.get("formatted_address", location_name)
            logger.info(f"Geocoded '{location_name}' to ({coords['lat']}, {coords['lng']}) - Formatted: {formatted_address}")
            return (coords["lat"], coords["lng"]), None
        else:
            error_message = f"Geocoding failed for '{location_name}'. Status: {data.get('status')}"
            if data.get('error_message'):
                error_message += f" - Google's error: {data['error_message']}"
            logger.warning(error_message)
            return None, error_message
    except requests.exceptions.Timeout:
        logger.error(f"Timeout during geocoding API call for '{location_name}'.")
        return None, "Geocoding service timed out."
    except requests.exceptions.RequestException as e:
        logger.error(f"Error calling Geocoding API for '{location_name}': {str(e)}")
        return None, f"Could not connect to geocoding service: {str(e)}"
    except Exception as e:
        logger.error(f"Unexpected error during geocoding '{location_name}': {str(e)}", exc_info=True)
        return None, "An unexpected error occurred during geocoding."


def haversine_distance(lat1, lon1, lat2, lon2):
    R = 6371000  # Radius of Earth in meters
    lat1_rad, lon1_rad = math.radians(lat1), math.radians(lon1)
    lat2_rad, lon2_rad = math.radians(lat2), math.radians(lon2)
    dlon = lon2_rad - lon1_rad
    dlat = lat2_rad - lat1_rad
    a = math.sin(dlat / 2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

def get_parking_near_location(location_input, initial_radius_meters=1000):
    if not GOOGLE_API_KEY or "YOUR_NEW_GOOGLE" in GOOGLE_API_KEY:
        logger.error("Google API Key is not configured for Places API.")
        return "Parking service API key is not configured. Please contact support."

    lat, lon = None, None
    geocoded_location_name = location_input # Will be updated if geocoding happens

    coords_match = re.search(r'Current Location \(([-\d.]+), ([-\d.]+)\)', location_input)
    if coords_match:
        try:
            lat = float(coords_match.group(1))
            lon = float(coords_match.group(2))
            logger.info(f"Using provided coordinates: ({lat}, {lon}) for '{location_input}'")
        except (ValueError, TypeError) as e:
            logger.error(f"Error parsing provided coordinates '{location_input}': {str(e)}")
            return "Sorry, I couldn't process your location coordinates. Please try entering a city name instead."
    else:
        coords, geocode_error = geocode_location(location_input.strip())
        if not coords:
            # Provide a more specific error from geocoding if available
            if "API key" in (geocode_error or "").lower(): # Check for API key specific errors
                 return "There's an issue with the location service API key. Please contact support."
            return geocode_error or f"Sorry, I couldn't find the location of '{location_input}'."
        lat, lon = coords
        # Use the formatted address from geocoding for clearer titles later
        # geocoded_location_name = # This was more complex, let's simplify for now. The Places API call will use lat/lon.

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        logger.error(f"Invalid geocoded coordinates: ({lat}, {lon}) for input '{location_input}'")
        return "Sorry, the location coordinates received were invalid. Please try a different location."

    radius = initial_radius_meters
    parking_data = None
    results = []

    for attempt in range(2): # Try with initial radius, then expanded
        params = {
            "location": f"{lat},{lon}",
            "radius": radius,
            "type": "parking",
            "key": GOOGLE_API_KEY,
            # "rankby": "distance" # Using rankby=distance means radius is ignored.
                                 # For "nearby" we often want things within a radius, sorted by distance.
                                 # Places API sorts by prominence by default if rankby is not set.
                                 # We will sort by distance manually after fetching.
        }
        logger.info(f"Searching for parking near ({lat},{lon}), radius: {radius}m (Attempt {attempt + 1})")

        try:
            response = requests.get(PLACES_API_URL, params=params, timeout=15)
            response.raise_for_status()
            parking_data = response.json()
        except requests.exceptions.Timeout:
            logger.error(f"Timeout calling Google Places API for ({lat},{lon}).")
            if attempt == 0: # Allow retry on timeout
                logger.info("Retrying Places API call after timeout.")
                radius = initial_radius_meters * 2.5 # Expand radius more aggressively on timeout retry
                continue
            return "Sorry, the parking service timed out. Please try again."
        except requests.exceptions.RequestException as e:
            logger.error(f"Error calling Google Places API: {str(e)}")
            return "Sorry, I couldn't connect to the parking service. Please try again in a moment."

        status = parking_data.get("status")
        if status != "OK":
            error_msg = parking_data.get("error_message", "Unknown API error")
            logger.error(f"Google Places API error: {status} - {error_msg}")
            if status == "REQUEST_DENIED":
                if "API key" in error_msg.lower():
                    return "There's an issue with the parking service API key. Please contact support."
                return f"Parking service request denied: {error_msg}"
            elif status == "OVER_QUERY_LIMIT":
                return "Parking service query limit reached. Please try again later."
            elif status == "ZERO_RESULTS":
                if attempt == 0:
                    radius = initial_radius_meters * 2.5 # Expand radius
                    logger.info(f"No parking found within {params['radius']}m, expanding radius to {radius}m")
                    continue
                # else, fall through to return "no results" message after retries
            else: # Other errors (INVALID_REQUEST, etc.)
                return f"Error fetching parking: {status} - {error_msg}"

        results = parking_data.get("results", [])
        if results:
            logger.info(f"Found {len(results)} parking results in attempt {attempt + 1}.")
            break # Exit loop if we found results
        elif attempt == 0: # No results on first attempt, log before retrying
            logger.info(f"Zero results in first attempt with radius {params['radius']}m. Expanding radius.")
            radius = initial_radius_meters * 2.5


    if not results:
        logger.info(f"No parking locations found within {radius}m of '{location_input}' ({lat},{lon}).")
        return f"Sorry, I couldn't find parking locations within a reasonable distance of '{location_input.split('(')[0].strip()}'."

    parking_list_structured = []
    for place in results:
        name = place.get("name", "Unknown Parking")
        address = place.get("vicinity", "Address not available")
        place_lat = place["geometry"]["location"]["lat"]
        place_lon = place["geometry"]["location"]["lng"]

        distance_meters = haversine_distance(lat, lon, place_lat, place_lon)
        distance_str = f"{int(distance_meters)}m" if distance_meters < 1000 else f"{distance_meters/1000:.1f}km"

        rating_val = place.get("rating")
        total_ratings = place.get("user_ratings_total")
        rating_str = f"{rating_val}/5 ({total_ratings} reviews)" if rating_val and total_ratings else "N/A"
        
        is_open_now = place.get("opening_hours", {}).get("open_now", None)
        status_str = "Open" if is_open_now else "Closed" if is_open_now is False else "Hours unknown"

        parking_list_structured.append({
            "name": name,
            "address": address,
            "distance_meters": distance_meters, # For sorting
            "distance_str": distance_str,       # For display
            "latitude": place_lat,
            "longitude": place_lon,
            "rating": rating_str,
            "status": status_str,
            "google_maps_url": f"https://www.google.com/maps/search/?api=1&query={place_lat},{place_lon}&query_place_id={place.get('place_id','')}"
        })

    # Sort by actual calculated distance
    parking_list_structured.sort(key=lambda p: p['distance_meters'])

    return {
        "type": "parking_list",
        "title": f"Found parking near {location_input.split('(')[0].strip()}:",
        "places": parking_list_structured[:5] # Return top 5 closest
    }


def validate_number_plate(plate):
    return bool(re.match(r'^[A-Z]{2}\d{1,2}[A-Z]{1,3}\d{1,4}$', plate)) # Made slightly more flexible

def lookup_vehicle(plate):
    try:
        # Normalize plate: remove spaces and convert to uppercase for lookup
        normalized_plate = re.sub(r'\s+', '', plate).upper()
        
        # Ensure 'Number Plate' column exists and is of string type for comparison
        if 'Number Plate' not in df.columns:
            logger.error("'Number Plate' column missing from DataFrame.")
            return "Vehicle database is not properly configured."
        
        # Case-insensitive and space-insensitive search if data might be messy
        # df['Number Plate'] = df['Number Plate'].astype(str).str.replace(r'\s+', '', regex=True).str.upper()
        # For now, assume df['Number Plate'] is already clean or use exact match after normalizing input plate.
        
        vehicle = df[df['Number Plate'].astype(str).str.replace(r'\s+', '', regex=True).str.upper() == normalized_plate]

        if not vehicle.empty:
            details = vehicle.iloc[0].to_dict()
            return {
                "type": "vehicle_details",
                "title": f"Vehicle Details for {plate.upper()}:",
                "details": [
                    {"label": "Owner", "value": details.get('Owner Name', 'N/A')},
                    {"label": "Vehicle", "value": details.get('Vehicle Type', 'N/A')},
                    {"label": "Color", "value": details.get('Color', 'N/A')},
                    {"label": "Parking Location", "value": details.get('Parking Location', 'N/A')},
                    {"label": "Entry Time", "value": details.get('Entry Time', 'N/A')}
                ]
            }
        return f"No vehicle found with number plate {plate.upper()}."
    except Exception as e:
        logger.error(f"Error looking up vehicle {plate}: {str(e)}", exc_info=True)
        return "Sorry, I couldn't look up the vehicle details due to an error."

def get_location_from_ip(ip_address):
    if not ip_address or ip_address in ["127.0.0.1", "::1"]:
        logger.info(f"Skipping IP geolocation for local/empty IP: {ip_address}")
        return None, None
    try:
        logger.info(f"Attempting IP geolocation for: {ip_address}")
        response = requests.get(f"http://ip-api.com/json/{ip_address}", timeout=5)
        response.raise_for_status()
        data = response.json()
        if data.get('status') == 'success':
            logger.info(f"IP Geolocation success for {ip_address}: lat={data['lat']}, lon={data['lon']}")
            return float(data['lat']), float(data['lon'])
        else:
            logger.warning(f"IP Geolocation for {ip_address} failed: {data.get('message', 'Unknown ip-api error')}")
            return None, None
    except requests.exceptions.Timeout:
        logger.error(f"Timeout during IP geolocation for {ip_address}")
        return None, None
    except requests.exceptions.RequestException as e:
        logger.error(f"IP Geolocation request failed for {ip_address}: {str(e)}")
        return None, None
    except Exception as e:
        logger.error(f"Unexpected error in IP geolocation for {ip_address}: {str(e)}", exc_info=True)
        return None, None


@app.route('/query', methods=['POST'])
def query_handler():
    global last_user_message, last_query_type_attempted # Access global variables
    try:
        data = request.form
        user_input_original = data.get('user_input', '').strip()
        user_input_lower = user_input_original.lower()
        latitude = data.get('latitude')
        longitude = data.get('longitude')
        logger.info(f"Query received: '{user_input_original}', Lat: {latitude}, Lon: {longitude}")

        if not user_input_original:
            # Update context for empty input
            last_user_message = user_input_original
            last_query_type_attempted = 'empty'
            return jsonify({"response": "Please provide a query."})

        # Check for greetings (using original input first, then processed)
        greetings_responses = {
            'hi': "Hello! 👋 I'm your parking assistant. How can I help?",
            'hello': "Hi there! 👋 How can I assist with your parking needs?",
            'hey': "Hey! 👋 What can I do for you regarding parking?",
            # ... (add all your greetings from before)
            'what can you do': ("I can help you:\n"
                                "1. Find parking near a location (e.g., 'parking near MG Road, Bengaluru')\n"
                                "2. Look up vehicle details by number plate (e.g., 'TS07AB1234')\n"
                                "3. Find parking near your current location (click 📍 or type 'parking near me')\n"
                                "How can I assist?"),
            'help': "Sure, I can help with finding parking or vehicle lookups. What do you need?"
        }
        greetings_responses['your capabilities'] = greetings_responses['what can you do']
        greetings_responses['what do you do'] = greetings_responses['what can you do']

        for greeting_key in sorted(greetings_responses.keys(), key=len, reverse=True):
            if greeting_key in user_input_lower:
                # If it's just a greeting and nothing else in original input
                if len(user_input_lower.replace(greeting_key, "").strip()) < 5 : # Allow for small typos or "please"
                    # Update memory before returning
                    last_user_message = user_input_original
                    last_query_type_attempted = 'greeting'
                    return jsonify({"response": greetings_responses[greeting_key]})

        # --- Simple Context Check for Follow-up Location ---
        user_input_to_process = user_input_original # Default to original input
        # Default type is set below based on processing outcome
        # current_query_type = 'unrecognized' # Removed initialization here

        # Heuristic: If last query was a parking search and current input doesn't contain
        # obvious parking/plate keywords, check if it might be a location.
        if last_query_type_attempted == 'parking_search':
            # Check if current input looks like a location and not a command/greeting/plate
            is_likely_location_followup = (
                len(user_input_original.split()) > 1 and # More than one word
                not any(keyword in user_input_lower for keyword in ['parking', 'park', 'find', 'search', 'near', 'at', 'in', 'for', 'what can you do', 'help']) and # No obvious commands
                not re.search(r'^[A-Z]{2}\s?\d{1,2}\s?[A-Z]{1,3}\s?\d{1,4}$', user_input_original.upper()) # Doesn't look like just a plate
            )

            if is_likely_location_followup:
                # Construct a combined query string
                combined_query = f"parking near {user_input_original.strip()}"
                user_input_to_process = combined_query
                logger.info(f"Context detected: Assuming follow-up location. Processing as: '{combined_query}'")
                # Query type will be updated based on matching the location_pattern below

        # --- End Context Check ---

        # Use the potentially combined input for processing
        user_input_lower_processed = user_input_to_process.lower()

        # Check for greetings (using original input first, then processed)
        # Re-checking greetings with processed input just in case context check added keywords
        # (though the heuristic is designed to avoid this). Prioritize original input matches.
        for greeting_key in sorted(greetings_responses.keys(), key=len, reverse=True):
            if greeting_key in user_input_lower: # Use original lower for greetings check
                # If it's just a greeting and nothing else in original input
                if len(user_input_lower.replace(greeting_key, "").strip()) < 5 : # Allow for small typos or "please"
                    # Update memory before returning
                    last_user_message = user_input_original
                    last_query_type_attempted = 'greeting'
                    return jsonify({"response": greetings_responses[greeting_key]})

        # Check for vehicle number plate query (more robust)
        # Typical Indian plate: 2 letters, 1-2 digits, 1-3 letters, 1-4 digits
        # Use the potentially combined input for regex search
        plate_pattern = r'\b([A-Z]{2}\s?\d{1,2}\s?[A-Z]{1,3}\s?\d{1,4})\b'
        plate_match = re.search(plate_pattern, user_input_to_process.upper()) # Use processed input
        if plate_match:
            plate_candidate = plate_match.group(1)
            # If the matched plate is essentially the entire processed query, process it.
            if len(re.sub(r'\s+', '', plate_candidate)) >= len(re.sub(r'\s+', '', user_input_to_process)) * 0.7 or \
               re.sub(r'\s+', '', user_input_to_process).startswith(re.sub(r'\s+', '', plate_candidate).lower().split()[0]): # Check start with processed input
                normalized_plate = re.sub(r'\s+', '', plate_candidate).upper()
                if validate_number_plate(normalized_plate): # Validate the normalized form
                    logger.info(f"Detected number plate query: {normalized_plate}")
                    response_data = lookup_vehicle(normalized_plate)
                    # Update memory before returning
                    last_user_message = user_input_original
                    last_query_type_attempted = 'vehicle_lookup'
                    return jsonify({"response": response_data})
                # else: don't return error, might be part of a location search query

        # Parking near a specific location
        # Order of checks is important. "Parking near me" should be checked before general "parking near X".
        nearby_keywords = [
            'parking near me', 'parking close to me', 'parking around here', 'parking nearby',
            'find parking here', 'parking in my area', 'current location parking'
        ]
        # Use processed input for keyword check
        is_nearby_query = any(keyword in user_input_lower_processed for keyword in nearby_keywords)

        if is_nearby_query:
            logger.info("Detected 'near me' type query.")
            # ... (geolocation logic remains the same, uses passed lat/lon)
            # If successful, get_parking_near_location is called and response_data is set.
            # If location is obtained and query processed, set type.
            response_data = None
            if latitude and longitude:
                try:
                    lat_f = float(latitude)
                    lon_f = float(longitude)
                    logger.info(f"Using browser geolocation: ({lat_f}, {lon_f})")
                    response_data = get_parking_near_location(f"Current Location ({lat_f}, {lon_f})")
                    if isinstance(response_data, dict) and response_data.get('type') == 'parking_list':
                        current_query_type = 'parking_search' # Successful search
                    else:
                         current_query_type = 'parking_search_failed' # Search attempted but failed/no results

                except (ValueError, TypeError) as e:
                    logger.error(f"Error parsing frontend coordinates for 'near me': {str(e)}")
                    response_data = "Sorry, I couldn't process your location coordinates. Please try entering a city name instead."
                    current_query_type = 'parking_search_failed'
                finally:
                    # Update memory before returning
                    last_user_message = user_input_original
                    last_query_type_attempted = current_query_type
                    return jsonify({"response": response_data})

            # Fall through to IP or error if no browser location
            client_ip = request.headers.get('X-Forwarded-For', request.remote_addr).split(',')[0].strip()
            ip_lat, ip_lon = get_location_from_ip(client_ip)
            if ip_lat and ip_lon:
                logger.info(f"Using IP geolocation for 'near me': ({ip_lat}, {ip_lon}) for IP {client_ip})")
                response_data = get_parking_near_location(f"Current Location ({ip_lat}, {ip_lon}) based on IP")
                if isinstance(response_data, dict) and response_data.get('type') == 'parking_list':
                    current_query_type = 'parking_search' # Successful search
                else:
                    current_query_type = 'parking_search_failed' # Search attempted but failed/no results
            else:
                logger.warning(f"Failed to get location from browser or IP for 'near me' query (IP: {client_ip}).")
                response_data = "I need your location to find nearby parking. Please:\\n" \
                                "1. Click the 📍 location button.\\n" \
                                "2. Or, allow location access in your browser (check 🔒 icon).\\n" \
                                "3. Alternatively, type a specific location (e.g., 'parking near UB City, Bengaluru')."
                current_query_type = 'parking_search_failed' # Location couldn't be obtained

            # Update memory before returning after processing near me query
            last_user_message = user_input_original
            last_query_type_attempted = current_query_type
            return jsonify({"response": response_data})

        # General parking location search (e.g., "parking near MG Road, Bengaluru")
        # Use processed input for regex search
        location_pattern = r'(?:parking|park|find parking|search for parking)\s+(?:near|at|in|for)\s+(.+)'
        location_match = re.search(location_pattern, user_input_lower_processed, re.IGNORECASE)
        if location_match:
            location_name = location_match.group(1).strip()
            # Check if it accidentally matched a number plate again
            if not re.fullmatch(plate_pattern, location_name.upper()): # if not just a plate
                logger.info(f"Detected parking query for specific location: '{location_name}'")
                response_data = get_parking_near_location(location_name)
                # Update memory before returning
                last_user_message = user_input_original
                if isinstance(response_data, dict) and response_data.get('type') == 'parking_list':
                     last_query_type_attempted = 'parking_search' # Successful search
                else:
                     last_query_type_attempted = 'parking_search_failed' # Search attempted but failed/no results

                return jsonify({"response": response_data})

        # If it looks like a location query but didn't match the pattern above
        # e.g. "MG Road Bengaluru parking"
        # Use processed input for keyword check
        if "parking" in user_input_lower_processed and len(user_input_to_process.split()) > 1:
            # Try to extract location by removing "parking" and related words
            potential_location = user_input_to_process # Use processed input
            for keyword in ["parking", "park", "find", "search for", "near", "at", "in", "for"]:
                potential_location = re.sub(r'\b' + re.escape(keyword) + r'\b', '', potential_location, flags=re.IGNORECASE).strip()

            if potential_location and len(potential_location) > 3 and not re.fullmatch(plate_pattern, potential_location.upper()): # and it's not just a plate
                logger.info(f"Attempting heuristic location search for: '{potential_location}' from query '{user_input_original}' (processed as: '{user_input_to_process}')")
                response_data = get_parking_near_location(potential_location)
                # Update memory before returning
                last_user_message = user_input_original
                if isinstance(response_data, dict) and response_data.get('type') == 'parking_list':
                    last_query_type_attempted = 'parking_search' # Successful search
                else:
                    last_query_type_attempted = 'parking_search_failed' # Search attempted but failed/no results

                return jsonify({"response": response_data})

        # If none of the above matched, it's an unrecognized query
        logger.info(f"Unrecognized query: '{user_input_original}' (processed as: '{user_input_to_process}')")
        response_data = "I'm not sure how to help with that. 🤔 You can ask for:\\n" \
                                  "- 'Parking near [specific place]'\\n" \
                                  "- Vehicle details by number plate\\n" \
                                  "- 'Parking near me' (or click 📍)"
        current_query_type = 'unrecognized' # Update type

        # --- Update Conversation Memory (Fallback) ---
        # This block is reached only if none of the specific intent checks above resulted in a return.
        # The query type would be 'unrecognized' by this point unless set earlier (which it isn't in this flow).
        # The memory is updated right before each return statement in the specific intent blocks.
        # We only need to update memory here if the flow falls through all checks without returning.
        # However, with returns added to each block, this fallback memory update is redundant if all paths return.
        # Let's ensure memory is updated in all return paths instead.
        # If the code reaches here, it means none of the intent checks returned, which implies it's unrecognized.
        last_user_message = user_input_original # Store original message
        last_query_type_attempted = current_query_type # Should be 'unrecognized' here
        # --- End Update Conversation Memory ---

        return jsonify({"response": response_data}) # Final return for unrecognized

    except Exception as e:
        logger.error(f"Critical error processing query '{data.get('user_input', '')}': {str(e)}", exc_info=True)
        # Update memory on critical error
        last_user_message = user_input_original
        last_query_type_attempted = 'error'
        return jsonify({"response": "Sorry, an unexpected error occurred on my end. Please try again."})


@app.route('/process_image', methods=['POST'])
def process_image_handler():
    global last_user_message, last_query_type_attempted # Access global variables
    try:
        if 'image' not in request.files:
            # Update memory for no image uploaded
            last_user_message = "Image Upload Attempt (No File)"
            last_query_type_attempted = 'image_upload_failed'
            return jsonify({"response": "No image uploaded."})

        uploaded_image = request.files['image']

        # --- Plate Detection Using Haar Cascade ---
        plate_to_lookup = None
        extracted_text = None
        image_process_status = 'failed'

        try:
            # Read the image file into a format OpenCV can use
            image_data = uploaded_image.read()
            nparr = np.frombuffer(image_data, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

            if img is None:
                logger.error("Failed to decode image.")
                last_user_message = "Image Uploaded (Decode Failed)"
                last_query_type_attempted = 'image_decode_failed'
                return jsonify({"response": "Could not process the uploaded image format."})

            gray_img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            
            # Detect plates using Haar Cascade
            if plate_cascade is not None:
                plates = plate_cascade.detectMultiScale(gray_img, 1.1, 4)
                logger.info(f"Haar Cascade detected {len(plates)} potential plates.")

                for (x, y, w, h) in plates:
                    plate_roi = gray_img[y:y+h, x:x+w]
                    
                    # OCR on the ROI
                    try:
                        current_extracted_text = pytesseract.image_to_string(plate_roi, config='--psm 7')
                        logger.info(f"Extracted text from Haar ROI: '{current_extracted_text.strip()}'")
                        
                        plate_candidate = re.sub(r'[^A-Z0-9]', '', current_extracted_text.strip().upper())
                        if plate_candidate and validate_number_plate(plate_candidate):
                            plate_to_lookup = plate_candidate
                            image_process_status = 'plate_detected_ocr_success'
                            break
                    except Exception as ocr_e:
                        logger.error(f"OCR error: {str(ocr_e)}")

            if not plate_to_lookup:
                image_process_status = 'plate_detection_failed'
                extracted_text = "No plates detected by Haar Cascade."

        except Exception as e:
            logger.error(f"Error processing image: {str(e)}", exc_info=True)
            return jsonify({"response": "Could not process the uploaded image."})

        # --- End Deep Learning (YOLOv5) and OCR Implementation ---

        # Use the extracted plate_to_lookup (if any) for the vehicle lookup
        if plate_to_lookup:
            logger.info(f"Using detected plate '{plate_to_lookup}' for lookup.")
            response_data = lookup_vehicle(plate_to_lookup)
            if isinstance(response_data, dict) and response_data.get("type") == "vehicle_details":
                response_data["title"] = f"From Image (detected {plate_to_lookup}): {response_data['title']}"
                # image_process_status already set to 'plate_detected_ocr_success'
            elif isinstance(response_data, str):
                 response_data = f"Detected {plate_to_lookup} from image. {response_data}"
                 if "No vehicle found" in response_data:
                      # image_process_status already set, maybe refine here if needed
                      pass
                 # else: image_process_status already set if successful OCR
            else:
                 # Handle cases where lookup_vehicle returns unexpected type
                 logger.error(f"Lookup vehicle returned unexpected type: {type(response_data)}")
                 response_data = "An internal error occurred after processing the image."
                 image_process_status = 'vehicle_lookup_unexpected_response_type'

        elif extracted_text and extracted_text != "No plates detected by AI." and extracted_text != "AI model not loaded.":
             # If text was extracted by OCR but not validated as a plate (only happens if YOLOv5 failed and we added a fallback)
             # In this YOLOv5-first approach, this branch might be less likely unless you add a different fallback.
             # This might be reached if YOLO finds something, Tesseract extracts text, but validation fails.
             cleaned_candidate = re.sub(r'[^A-Z0-9]', '', extracted_text.strip().upper())
             response_data = f"Processed image. Could not recognize a valid number plate. Detected text (cleaned): '{cleaned_candidate}'"
             logger.warning(f"Processed image, no valid plate found after detection/OCR. Cleaned text: '{cleaned_candidate}'")
             image_process_status = 'plate_detected_validation_failed'
        else:
            # If no plate was detected by YOLOv5 and no valid plate was found by OCR
            if extracted_text in ["No plates detected by AI.", "AI model not loaded."]:
                 response_data = f"Processed image. {extracted_text}"
                 logger.warning(response_data)
                 # image_process_status already set in the YOLOv5 check branches
            else:
                response_data = "Could not detect any text or number plate in the uploaded image." # If nothing was extracted at all
                logger.warning("Processed image, no text or valid plate extracted.")
                image_process_status = 'no_text_extracted'

        # Update memory before returning from image processing
        last_user_message = "Image Uploaded"
        # Use the most specific status for memory
        last_query_type_attempted = 'image_processed_' + image_process_status

        return jsonify({"response": response_data})

    except Exception as e:
        logger.error(f"Critical error in image processing handler: {str(e)}", exc_info=True)
        # Update memory on critical error for image processing
        last_user_message = "Image Uploaded (Critical Error)"
        last_query_type_attempted = 'image_process_critical_error'
        return jsonify({"response": "Sorry, I couldn't process the image due to an error."})


if __name__ == '__main__':
    if not os.path.exists('public'):
        os.makedirs('public', exist_ok=True)
    if GOOGLE_API_KEY == "YOUR_NEW_GOOGLE_PLACES_AND_GEOCODING_API_KEY" or \
       GEMINI_API_KEY == "YOUR_NEW_GEMINI_API_KEY":
        logger.critical("\n" + "="*60 +
                         "\nCRITICAL: API KEYS ARE NOT SET IN THE CODE!" +
                         "\nPlease replace placeholder API keys with your actual new keys." +
                         "\n" + "="*60)
    # Initial memory state on startup
    last_user_message = ""
    last_query_type_attempted = None

    # Ensure we have a try-except block around the app.run call as well for top-level errors
    try:
        app.run(host='0.0.0.0', port=3000, debug=True)
    except Exception as e:
        logger.critical(f"Failed to start Flask application: {str(e)}", exc_info=True)