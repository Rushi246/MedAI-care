from flask import Blueprint, render_template
from flask_login import current_user, login_required

from app.extensions import db
from app.models import ExerciseRecommendation, MedicalReport
from app.services.ai_service import generate_exercise_recommendations

exercise_bp = Blueprint("exercise", __name__)


@exercise_bp.route("/")
@login_required
def index():
    recommendations = ExerciseRecommendation.query.filter_by(user_id=current_user.id).order_by(ExerciseRecommendation.created_at.desc()).all()
    if not recommendations:
        latest_report = MedicalReport.query.filter_by(user_id=current_user.id).order_by(MedicalReport.uploaded_at.desc()).first()
        if latest_report and latest_report.extracted_results:
            parsed_results = [
                {
                    "test_name": result.test_name,
                    "result": result.result,
                    "unit": result.unit,
                    "reference_range": result.reference_range,
                }
                for result in latest_report.extracted_results
            ]
            ai_recommendations = generate_exercise_recommendations(parsed_results, {
                "full_name": current_user.full_name,
                "age": getattr(current_user, 'age', None),
                "height": current_user.height,
                "weight": current_user.weight,
                "gender": current_user.gender,
            })
            if ai_recommendations:
                for item in ai_recommendations:
                    db.session.add(ExerciseRecommendation(
                        user_id=current_user.id,
                        activity=item.get("activity", "Exercise"),
                        description=item.get("description", "A simple activity to support health."),
                        duration=item.get("duration", "15 min"),
                    ))
                db.session.commit()
                recommendations = ExerciseRecommendation.query.filter_by(user_id=current_user.id).order_by(ExerciseRecommendation.created_at.desc()).all()

    return render_template("exercise/index.html", recommendations=recommendations)
