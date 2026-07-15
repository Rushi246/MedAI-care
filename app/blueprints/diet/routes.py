from flask import Blueprint, render_template
from flask_login import current_user, login_required

from app.extensions import db
from app.models import DietRecommendation, MedicalReport
from app.services.ai_service import generate_diet_recommendations


diet_bp = Blueprint("diet", __name__)


@diet_bp.route("/")
@login_required
def index():
    recommendations = DietRecommendation.query.filter_by(user_id=current_user.id).order_by(DietRecommendation.created_at.desc()).all()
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
            ai_recommendations = generate_diet_recommendations(parsed_results, {
                "full_name": current_user.full_name,
                "age": getattr(current_user, 'age', None),
                "height": current_user.height,
                "weight": current_user.weight,
                "gender": current_user.gender,
            })
            if ai_recommendations:
                for item in ai_recommendations:
                    db.session.add(DietRecommendation(
                        user_id=current_user.id,
                        meal_type=item.get("meal_type", "General"),
                        title=item.get("title", "Healthy choice"),
                        description=item.get("description", "Follow a balanced meal plan."),
                    ))
                db.session.commit()
                recommendations = DietRecommendation.query.filter_by(user_id=current_user.id).order_by(DietRecommendation.created_at.desc()).all()

    return render_template("diet/index.html", recommendations=recommendations)
