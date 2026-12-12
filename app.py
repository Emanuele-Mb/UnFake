import os
os.environ["TOKENIZERS_PARALLELISM"] = "false"

import re
import sys
import time
import asyncio
import argparse

from flask import send_from_directory
from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv

# Parse CLI flags for verbose pipeline logging
_parser = argparse.ArgumentParser(add_help=False)
_parser.add_argument(
    "--verbose",
    action="store_true",
    default=False,
    help="Print pipeline verbose output to terminal (generated queries, articles retrieved, analysis details...)",
)
_args, _ = _parser.parse_known_args()
VERBOSE = _args.verbose

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE_DIR, "src"))

load_dotenv()

from headline_analyst.utils.config_loader import load_config
from headline_analyst.analyzer.framing_analysis import warmup_emotion_classifier
from headline_analyst.retrieval_pipeline import gather_articles
from database.managment.firebase_manager import FirebaseManager
from headline_analyst.analyzer_pipeline import analyze_headlines
from database.analysis.feedback_stats import generate_report
from headline_analyst.fetchers import (
    fetch_from_google_news,
    fetch_from_duckduckgo,
    fetch_breaking_google_news,
    fetch_breaking_duckduckgo,
)

app = Flask(
    __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/static",
)

CORS(app)

# Preload local RoBERTa emotion model on server startup
if __name__ != "__main__" or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
    try:
        _cfg = load_config()
        warmup_emotion_classifier(_cfg["hf_emotions_detector"]["model"])
        print("Local RoBERTa emotion model loaded successfully.")
    except Exception as e:
        print(f"WARNING: Unable to preload local RoBERTa model: {e}")

# Initialize Firebase connection if credentials exist
FIREBASE_CERT_PATH = os.path.join(BASE_DIR, "firebase-credentials.json")
firebase_manager = None

if os.path.exists(FIREBASE_CERT_PATH):
    try:
        firebase_manager = FirebaseManager(FIREBASE_CERT_PATH)
        print("Firebase connected successfully.")
    except Exception as e:
        print(f"Error initializing Firebase: {e}")
else:
    print(f"Firebase credentials not found in {FIREBASE_CERT_PATH}")

USE_RSS = True
COUNTRY_LANG_MAP = {
    "US": "en",
    "GB": "en",
    "IT": "it",
    "FR": "fr",
    "DE": "de",
    "ES": "es",
    "CA": "en",
    "AU": "en",
}

BREAKING_CACHE: dict[tuple[str, str], tuple[float, list[dict]]] = {}
BREAKING_CACHE_TTL = 600


@app.route("/")
def index():
    """Renders the main home page."""
    return render_template("index.html")


@app.route("/analytics")
def analytics_page():
    """Renders the analytics dashboard page."""
    return render_template("analytics.html")


@app.route("/about")
def about_page():
    """Renders the about page."""
    return render_template("about.html")


def sanitize_query(raw: str) -> str:
    """Strips punctuation and normalizes whitespace in a search query."""
    cleaned = re.sub(r"[^\w\s]", " ", raw, flags=re.UNICODE)
    cleaned = cleaned.replace("_", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def _analyze_and_serialize(articles) -> list[dict]:
    """Runs the NLP analysis pipeline on fetched articles and serializes them into JSON-ready dicts."""
    if not articles:
        return []

    # Execute async headline analysis pipeline
    try:
        analyses = asyncio.run(
            analyze_headlines(articles, useEmotionClassifier=True, verbose=VERBOSE)
        )
    except Exception as e:
        print(f"CRITICAL ERROR ({e}).")
        analyses = []

    analysis_by_idx = {an.headline_index: an for an in analyses}

    # Merge raw article metadata with extracted framing, stance, and emotion attributes
    result = []
    for i, a in enumerate(articles):
        analysis = analysis_by_idx.get(i)

        frame_val = "OTHER"
        character_roles_val = []
        biases_val = {}
        focuses_val = []
        stance_val = {"target": "", "stance": "NEUTRAL", "attributed": False}
        sentiment_val = ["NEUTRAL"]
        intensity_val = 1

        if analysis:
            if hasattr(analysis, "frame") and analysis.frame:
                frame_val = analysis.frame.name
            if hasattr(analysis, "character_roles") and analysis.character_roles:
                character_roles_val = [
                    {"entity": r.entity, "role": r.role.name}
                    for r in analysis.character_roles
                ]
            if hasattr(analysis, "focus") and analysis.focus:
                focuses_val = [f.name for f in analysis.focus]
            if hasattr(analysis, "stance") and analysis.stance:
                stance_val = {
                    "target": analysis.stance.target,
                    "stance": analysis.stance.stance.name,
                    "attributed": bool(analysis.stance.attributed),
                }
            if hasattr(analysis, "tone_intensity"):
                intensity_val = analysis.tone_intensity
            if hasattr(analysis, "emotions") and analysis.emotions:
                sentiment_val = [e.label.name for e in analysis.emotions]
            if hasattr(analysis, "biases") and analysis.biases:
                biases_val = {b.name: score for b, score in analysis.biases.items()}

        result.append({
            "title": a.title,
            "source": a.source,
            "description": a.description or "",
            "url": a.url,
            "published_at": a.published_at.isoformat() if a.published_at else None,
            "sentiment": sentiment_val,
            "frame": frame_val,
            "tone_intensity": intensity_val,
            "character_roles": character_roles_val,
            "biases": biases_val,
            "focuses": focuses_val,
            "stance": stance_val,
        })

    return result


def _handle_breaking(country: str, engine: str, force_refresh: bool = False):
    """Fetches, analyzes, and caches breaking news for a given country and search engine."""
    lang = COUNTRY_LANG_MAP.get(country, "en")
    cache_key = (country, engine)
    now = time.time()

    # Return cached results if within TTL
    if not force_refresh and cache_key in BREAKING_CACHE:
        cached_ts, cached_articles = BREAKING_CACHE[cache_key]
        if now - cached_ts < BREAKING_CACHE_TTL:
            return jsonify({"articles": cached_articles, "cached": True, "lang": lang})

    if engine == "google":
        articles = fetch_breaking_google_news(lang=lang, country=country, max_results=25)
    else:
        articles = fetch_breaking_duckduckgo(lang=lang, country=country, max_results=25)

    serialized = _analyze_and_serialize(articles)
    if serialized:
        BREAKING_CACHE[cache_key] = (now, serialized)

    return jsonify({"articles": serialized, "cached": False, "lang": lang})


@app.route("/breaking", methods=["GET", "POST"])
def breaking():
    """Endpoint for retrieving analyzed breaking news headlines."""
    if request.method == "POST":
        data = request.get_json() or {}
        country = data.get("country", "US").upper()
        engine = data.get("engine", "duckduckgo").lower()
        force_refresh = bool(data.get("refresh", False))
    else:
        country = request.args.get("country", "US").upper()
        engine = request.args.get("engine", "duckduckgo").lower()
        force_refresh = request.args.get("refresh", "false").lower() == "true"

    try:
        return _handle_breaking(country=country, engine=engine, force_refresh=force_refresh)
    except Exception as e:
        print("BREAKING ERROR:", str(e))
        return jsonify({"error": str(e)}), 500


@app.route("/search", methods=["GET", "POST"])
def search():
    """Endpoint for searching and analyzing headlines for a specific event."""
    if request.method == "POST":
        data = request.get_json() or {}
        mode = data.get("mode", "search").lower()
        event = sanitize_query(data.get("event", data.get("q", "")))
        country = data.get("country", "US").upper()
        engine = data.get("engine", "duckduckgo").lower()
        force_refresh = bool(data.get("refresh", False))
    else:
        mode = request.args.get("mode", "search").lower()
        event = sanitize_query(request.args.get("event", request.args.get("q", "")))
        country = request.args.get("country", "US").upper()
        engine = request.args.get("engine", "duckduckgo").lower()
        force_refresh = request.args.get("refresh", "false").lower() == "true"

    if mode == "breaking":
        try:
            return _handle_breaking(country=country, engine=engine, force_refresh=force_refresh)
        except Exception as e:
            print("BREAKING ERROR:", str(e))
            return jsonify({"error": str(e)}), 500

    if not event:
        return jsonify({"error": "Missing search parameter"}), 400

    lang = COUNTRY_LANG_MAP.get(country, "en")

    # Fetch articles from the selected engine and analyze them
    try:
        if engine == "google":
            articles = fetch_from_google_news(event, lang=lang, country=country)
        else:
            articles = fetch_from_duckduckgo(event, lang=lang, country=country)

        serialized = _analyze_and_serialize(articles)
        return jsonify({"articles": serialized})

    except Exception as e:
        print("SEARCH ERROR:", str(e))
        return jsonify({"error": str(e)}), 500


@app.route("/feedback", methods=["POST"])
def feedback():
    """Saves user feedback to Firestore."""
    if firebase_manager is None:
        return jsonify({"error": "Database not available"}), 503

    try:
        data = request.get_json()
        event = data.get("event")
        rating = data.get("rating")
        comment = data.get("comment", "")

        if not event or rating is None:
            return jsonify({"error": "Incomplete data"}), 400

        firebase_manager.save_feedback(event, rating, comment)
        return jsonify({"status": "success"}), 201

    except Exception as e:
        print("FEEDBACK ERROR:", str(e))
        return jsonify({"error": str(e)}), 500


@app.route("/favicon.ico")
def favicon():
    """Serves the application favicon."""
    return send_from_directory(app.static_folder, "favicon.ico", mimetype="image/png")


@app.route("/api/analytics-data")
def get_analytics_data():
    """Aggregates feedback statistics and top reviews for the analytics dashboard."""
    if firebase_manager is None:
        print("DIAGNOSTIC: firebase_manager is None!")
        return jsonify({"error": "Database not available"}), 503

    try:
        raw_data = firebase_manager.get_all_feedbacks()
        report = generate_report(raw_data)

        if not report:
            return jsonify({
                "total": 0,
                "average_rating": 0,
                "topic_stats": [],
                "top_reviews": [],
            })

        import pandas as pd
        df = pd.DataFrame(raw_data)

        # Exclude generic breaking news queries from topic stats
        topic_stats = [
            t for t in report["by_topic"].reset_index().to_dict(orient="records")
            if not str(t.get("event_query", "")).lower().startswith("breaking news")
        ]

        # Filter high-rated reviews with non-empty comments
        top_reviews = []
        if not df.empty and "comment" in df.columns:
            mask = (df["rating"] >= 8) & (df["comment"].notna()) & (df["comment"].str.strip() != "")
            top_reviews = df[mask].sort_values(by="rating", ascending=False).head(10).to_dict(orient="records")

        return jsonify({
            "total": int(report["total"]),
            "average_rating": round(float(report["average_rating"]), 2),
            "topic_stats": topic_stats,
            "top_reviews": top_reviews,
        })

    except Exception as e:
        print("ANALYTICS BACKEND ERROR:", str(e))
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
