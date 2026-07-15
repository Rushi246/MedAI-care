from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Appointment

appointments_bp = Blueprint("appointments", __name__)


@appointments_bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "POST":
        appointment = Appointment(
            user_id=current_user.id,
            doctor_name=request.form.get("doctor_name", "").strip(),
            hospital=request.form.get("hospital", "").strip(),
            appointment_date=request.form.get("appointment_date", "").strip(),
            appointment_time=request.form.get("appointment_time", "").strip(),
            purpose=request.form.get("purpose", "").strip(),
            notes=request.form.get("notes", "").strip(),
        )
        if appointment.doctor_name and appointment.hospital and appointment.appointment_date:
            db.session.add(appointment)
            db.session.commit()
            flash("Appointment added.", "success")
        else:
            flash("Doctor, hospital, and date are required.", "danger")
        return redirect(url_for("appointments.index"))

    appointments = Appointment.query.filter_by(user_id=current_user.id).order_by(Appointment.appointment_date.asc()).all()
    return render_template("appointments/index.html", appointments=appointments)
