import os
import json
import traceback

from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv

load_dotenv()

from services.route_parser import parse_gpx_data
from services.ridewithgps import fetch_rwgps_route
from services.bikereg_scraper import scrape_bikereg, fetch_categories
from services.weather import get_wind_forecast
from services.wind_analysis import analyze_wind_exposure
from services.tactics_engine import generate_tactics

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB upload limit


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/bikereg/categories", methods=["POST"])
def bikereg_categories():
    url = request.form.get("bikereg_url", "").strip()
    if not url:
        return jsonify({"error": "No BikeReg URL provided."}), 400

    result = fetch_categories(url)
    if "error" in result and not result.get("categories"):
        return jsonify(result), 400

    return jsonify(result)


@app.route("/api/analyze", methods=["POST"])
def analyze():
    try:
        route_url = request.form.get("route_url", "").strip()
        bikereg_url = request.form.get("bikereg_url", "").strip()
        bikereg_category_id = request.form.get("bikereg_category_id", "").strip()
        race_date = request.form.get("race_date", "").strip()
        race_time = request.form.get("race_time", "09:00").strip()
        laps = int(request.form.get("laps", 1))
        gpx_file = request.files.get("gpx_file")

        # --- Route data ---
        route_data = None
        if gpx_file and gpx_file.filename:
            raw = gpx_file.read().decode("utf-8")
            route_data = parse_gpx_data(raw)
        elif route_url:
            route_data = fetch_rwgps_route(route_url)

        if not route_data or not route_data.get("points"):
            return jsonify({"error": "Could not load route data. Provide a valid RideWithGPS URL or upload a GPX file."}), 400

        # --- Weather ---
        wind_data = None
        if race_date:
            first = route_data["points"][0]
            wind_data = get_wind_forecast(first["lat"], first["lon"], race_date)

        # --- Wind analysis ---
        wind_analysis = None
        if wind_data:
            start_hour = int(race_time.split(":")[0])
            wind_analysis = analyze_wind_exposure(route_data, wind_data, start_hour)

        # --- BikeReg ---
        team_data = None
        if bikereg_url:
            team_data = scrape_bikereg(
                bikereg_url,
                category_id=bikereg_category_id or None,
            )

        # --- AI Tactics ---
        tactics = generate_tactics(
            route_data=route_data,
            wind_analysis=wind_analysis,
            wind_data=wind_data,
            team_data=team_data,
            laps=laps,
            race_date=race_date,
            race_time=race_time,
        )

        return jsonify({
            "route": route_data,
            "wind_data": wind_data,
            "wind_analysis": wind_analysis,
            "team_data": team_data,
            "tactics": tactics,
            "laps": laps,
        })

    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
