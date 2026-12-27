# Smart Parking Assistant

A chat assistant that finds parking near a place, looks up a parked vehicle, and reads number plates from photos.

![Chat showing a vehicle lookup](docs/screenshot.png)

## What it does

- **Parking search:** "parking near MG Road, Bengaluru", or 📍 for your current location. Shows the 5 closest results from Google Maps, with distance, rating and opening status.
- **Vehicle lookup:** type a number plate such as `TN17LO5986`.
- **Plate from a photo:** OpenCV finds the plate, Tesseract reads it, and common mix-ups (O/0, S/5) are corrected using the plate layout.

The assistant uses rules, not a language model, so the same question always gives the same answer.

## Run it

Needs Python 3.10+ and, for photos, [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html).

```bash
pip install -r requirements.txt
cp .env.example .env      # add your Google key for parking search
python server.py          # http://127.0.0.1:3000
```

Vehicle lookup and photo reading work without a Google key.

## API

| Method | Path | Form fields |
|---|---|---|
| POST | `/query` | `user_input`, optional `latitude` and `longitude` |
| POST | `/process_image` | `image` (8 MB at most) |
| GET | `/health` | none |

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Google Maps is replaced by a stand-in during tests.

## Good to know

- `pldc.csv` holds 500 made-up records. Owner names and phone numbers are never returned by the API.
- On 120 generated plate images with blur and noise, 112 were read correctly. Real photos are harder: the detector was trained on Russian plates, and it has not been measured on real Indian ones.
- The parking search uses Google's older Places API. New Google Cloud projects may need to switch to Places API (New).
- Changed classes in the page? Rebuild the styles: `npx tailwindcss@3 -o public/tailwind.css --content './public/*.{html,js}' --minify`

**Stack:** Python, Flask, pandas, OpenCV, Tesseract, JavaScript, Tailwind CSS
