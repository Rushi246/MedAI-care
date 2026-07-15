from flask import Blueprint, render_template
from flask_login import login_required, current_user

from app.extensions import db
from app.models import Appointment, HealthMetric, Medicine, MedicalReport


def _safe_metric_series(metrics, fallback):
    values = [metric.value for metric in metrics[-6:]]
    return values if values else fallback


dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard")
@login_required
def index():
    if not current_user.health_metrics:
        defaults = [
            ("Hemoglobin", 13.5),
            ("Blood Sugar", 95.0),
            ("Cholesterol", 180.0),
            ("Weight", current_user.weight or 70.0),
            ("BMI", current_user.bmi or 24.0),
        ]
        for name, value in defaults:
            db.session.add(HealthMetric(user_id=current_user.id, metric_name=name, value=value))
        db.session.commit()

    latest_reports = MedicalReport.query.filter_by(user_id=current_user.id).order_by(MedicalReport.uploaded_at.desc()).limit(3).all()
    latest_summary = latest_reports[0].ai_summary if latest_reports else "No summaries yet. Upload a report to get started."
    medicines = Medicine.query.filter_by(user_id=current_user.id).order_by(Medicine.created_at.desc()).limit(4).all()
    appointments = Appointment.query.filter_by(user_id=current_user.id).order_by(Appointment.appointment_date.asc()).limit(4).all()

    metric_names = ["Hemoglobin", "Blood Sugar", "Cholesterol", "Weight", "BMI"]
    metric_data = {}
    for name in metric_names:
        metrics = HealthMetric.query.filter_by(user_id=current_user.id, metric_name=name).order_by(HealthMetric.recorded_on.asc()).all()
        fallback = {
            "Hemoglobin": [13.5],
            "Blood Sugar": [95.0],
            "Cholesterol": [180.0],
            "Weight": [current_user.weight or 70.0],
            "BMI": [current_user.bmi or 24.0],
        }.get(name, [0.0])
        metric_data[name] = _safe_metric_series(metrics, fallback)

    return render_template(
        "dashboard/index.html",
        latest_reports=latest_reports,
        latest_summary=latest_summary,
        medicines=medicines,
        appointments=appointments,
        metric_data=metric_data,
    )
