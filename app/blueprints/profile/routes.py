from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.utils.helpers import calculate_bmi

profile_bp = Blueprint("profile", __name__)


@profile_bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "POST":
        current_user.height = request.form.get("height", type=float)
        current_user.weight = request.form.get("weight", type=float)
        current_user.emergency_contact = request.form.get("emergency_contact", "").strip() or None
        current_user.medical_notes = request.form.get("medical_notes", "").strip() or None
        current_user.blood_group = request.form.get("blood_group", "").strip() or None
        current_user.gender = request.form.get("gender", "").strip() or None
        db.session.commit()
        flash("Profile updated successfully.", "success")
        return redirect(url_for("profile.index"))

    return render_template("profile/index.html", bmi=calculate_bmi(current_user.height, current_user.weight))
