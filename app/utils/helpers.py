import os
import re
from datetime import datetime
from pathlib import Path

from flask import current_app


ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def ensure_user_dir(user_id):
    directory = Path(current_app.config["UPLOAD_FOLDER"]) / str(user_id)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def sanitize_filename(filename):
    base = Path(filename).name
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base)
    return base


def calculate_bmi(height_cm, weight_kg):
    if not height_cm or not weight_kg:
        return None
    height_m = height_cm / 100
    if height_m <= 0:
        return None
    return round(weight_kg / (height_m * height_m), 1)


def parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
