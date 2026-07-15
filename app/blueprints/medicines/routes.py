from datetime import date, datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Medicine
from flask import jsonify
from app.services.ai_service import fetch_medicine_purpose

medicines_bp = Blueprint("medicines", __name__)


@medicines_bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "POST":
        medicine = Medicine(
            user_id=current_user.id,
            name=request.form.get("name", "").strip(),
            dosage=request.form.get("dosage", "").strip(),
            frequency=request.form.get("frequency", "").strip(),
            morning=bool(request.form.get("morning")),
            afternoon=bool(request.form.get("afternoon")),
            night=bool(request.form.get("night")),
            start_date=request.form.get("start_date", ""),
            end_date=request.form.get("end_date", ""),
            notes=request.form.get("notes", "").strip(),
            reminder_time=request.form.get("reminder_time", "").strip(),
            food_timing=request.form.get("food_timing", "").strip(),
        )
        if medicine.name and medicine.dosage and medicine.frequency:
            db.session.add(medicine)
            db.session.commit()
            flash("Medicine added.", "success")
        else:
            flash("Medicine name, dosage, and frequency are required.", "danger")
        return redirect(url_for("medicines.index"))

    medicines = Medicine.query.filter_by(user_id=current_user.id).order_by(Medicine.created_at.desc()).all()
    today = date.today().isoformat()
    # Exclude medicines that have been marked completed
    today_medicines = [m for m in medicines if (m.start_date <= today <= m.end_date) and not getattr(m, 'completed', False)]
    return render_template("medicines/index.html", medicines=medicines, today_medicines=today_medicines)



@medicines_bp.route('/complete/<int:medicine_id>', methods=['POST'])
@login_required
def complete_medicine(medicine_id):
    medicine = Medicine.query.filter_by(id=medicine_id, user_id=current_user.id).first()
    if not medicine:
        flash("Medicine not found.", "danger")
        return redirect(url_for("medicines.index"))
    medicine.completed = True
    db.session.commit()
    flash("Marked medicine as taken.", "success")
    return redirect(url_for("medicines.index"))


@medicines_bp.route('/delete/<int:medicine_id>', methods=['POST'])
@login_required
def delete_medicine(medicine_id):
    medicine = Medicine.query.filter_by(id=medicine_id, user_id=current_user.id).first()
    if not medicine:
        flash("Medicine not found.", "danger")
        return redirect(url_for("medicines.index"))
    db.session.delete(medicine)
    db.session.commit()
    flash("Medicine deleted.", "success")
    return redirect(url_for("medicines.index"))


@medicines_bp.route('/reminders', methods=['GET'])
@login_required
def reminders():
    """Return JSON of today's active, not-completed medicine reminders with scheduled times."""
    medicines = Medicine.query.filter_by(user_id=current_user.id).all()
    today = date.today().isoformat()
    reminders = []
    for m in medicines:
        if not (m.start_date <= today <= m.end_date):
            continue
        if getattr(m, 'completed', False):
            continue
        reminder_time = getattr(m, 'reminder_time', '') or ''
        if not reminder_time:
            continue
        reminders.append({
            'id': m.id,
            'name': m.name,
            'dosage': m.dosage,
            'time': reminder_time[:5],
            'slot': 'custom',
            'food_timing': m.food_timing or '',
        })
    return { 'reminders': reminders }



@medicines_bp.route('/lookup', methods=['GET'])
@login_required
def lookup_medicine():
    name = request.args.get('name', '').strip()
    if not name:
        return jsonify({'purpose': ''})
    purpose = fetch_medicine_purpose(name) or ''
    return jsonify({'purpose': purpose})
