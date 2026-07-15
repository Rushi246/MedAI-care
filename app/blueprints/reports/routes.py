import os
from pathlib import Path

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import DietRecommendation, ExerciseRecommendation, ExtractedResult, HealthMetric, MedicalReport
from app.services.ai_service import (
    extract_cbc_report_with_groq,
    generate_ai_summary,
    generate_diet_recommendations,
    generate_exercise_recommendations,
)
from app.services.report_parser import extract_text, parse_extracted_results
from app.utils.helpers import allowed_file, ensure_user_dir, sanitize_filename

reports_bp = Blueprint("reports", __name__)


@reports_bp.route("/")
@login_required
def list_reports():
    reports = MedicalReport.query.filter_by(user_id=current_user.id).order_by(MedicalReport.uploaded_at.desc()).all()
    return render_template("reports/list.html", reports=reports)


@reports_bp.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        if "file" not in request.files:
            flash("No file chosen.", "danger")
            return redirect(request.url)

        uploaded_file = request.files["file"]
        if uploaded_file.filename == "":
            flash("No selected file.", "danger")
            return redirect(request.url)

        if not allowed_file(uploaded_file.filename):
            flash("Only PDF, JPG, and PNG files are supported.", "danger")
            return redirect(request.url)

        report_type = request.form.get("report_type", "CBC")
        directory = ensure_user_dir(current_user.id)
        filename = sanitize_filename(uploaded_file.filename)
        file_path = directory / filename
        uploaded_file.save(file_path)

        text = extract_text(str(file_path))
        parsed_results = None
        if report_type == "CBC" and os.getenv("GROQ_API_KEY"):
            groq_rows = extract_cbc_report_with_groq(text)
            if groq_rows:
                parsed_results = []
                for row in groq_rows:
                    parsed_results.append({
                        "test_name": row.get("test_name", "Unknown test"),
                        "result": row.get("result", "not found"),
                        "unit": "",
                        "reference_range": row.get("reference_range", "not found"),
                    })

        if not parsed_results:
            parsed_results = parse_extracted_results(text)

        report = MedicalReport(
            user_id=current_user.id,
            original_filename=filename,
            file_path=str(file_path),
            report_type=report_type,
            status="Processed",
            ai_summary="",
        )
        db.session.add(report)
        db.session.flush()

        for item in parsed_results:
            db.session.add(
                ExtractedResult(
                    report_id=report.id,
                    test_name=item["test_name"],
                    result=item.get("result"),
                    unit=item.get("unit"),
                    reference_range=item.get("reference_range"),
                )
            )

        summary = generate_ai_summary(parsed_results, {
            "full_name": current_user.full_name,
            "age": 30,
            "height": current_user.height,
            "weight": current_user.weight,
            "gender": current_user.gender,
        }, raw_report_text=text)
        report.ai_summary = summary

        # Regenerate AI diet and exercise recommendations for the latest report.
        DietRecommendation.query.filter_by(user_id=current_user.id).delete()
        ExerciseRecommendation.query.filter_by(user_id=current_user.id).delete()

        if parsed_results and any(item.get("result") and item.get("result") != "Pending review" for item in parsed_results):
            diet_recs = generate_diet_recommendations(parsed_results, {
                "full_name": current_user.full_name,
                "age": 30,
                "height": current_user.height,
                "weight": current_user.weight,
                "gender": current_user.gender,
            }, raw_report_text=text)
            for item in diet_recs:
                db.session.add(DietRecommendation(
                    user_id=current_user.id,
                    meal_type=item.get("meal_type", "General"),
                    title=item.get("title", "Healthy choice"),
                    description=item.get("description", "Follow a balanced meal plan."),
                ))

            exercise_recs = generate_exercise_recommendations(parsed_results, {
                "full_name": current_user.full_name,
                "age": 30,
                "height": current_user.height,
                "weight": current_user.weight,
                "gender": current_user.gender,
            }, raw_report_text=text)
            for item in exercise_recs:
                db.session.add(ExerciseRecommendation(
                    user_id=current_user.id,
                    activity=item.get("activity", "Exercise"),
                    description=item.get("description", "A simple activity to support health."),
                    duration=item.get("duration", "15 min"),
                ))

        for metric_name, default_value in (("Hemoglobin", 13.5), ("Blood Sugar", 95.0), ("Cholesterol", 180.0)):
            if not HealthMetric.query.filter_by(user_id=current_user.id, metric_name=metric_name).first():
                db.session.add(HealthMetric(user_id=current_user.id, metric_name=metric_name, value=default_value))

        db.session.commit()
        flash("Report uploaded and analyzed successfully.", "success")
        return redirect(url_for("reports.list_reports"))

    return render_template("reports/upload.html")


@reports_bp.route("/<int:report_id>/delete", methods=["POST"])
@login_required
def delete_report(report_id):
    report = MedicalReport.query.filter_by(id=report_id, user_id=current_user.id).first()
    if not report:
        flash("Report not found.", "danger")
        return redirect(url_for("reports.list_reports"))
    
    try:
        # Delete associated extracted results
        ExtractedResult.query.filter_by(report_id=report_id).delete()
        
        # Delete the file if it exists
        if report.file_path and Path(report.file_path).exists():
            Path(report.file_path).unlink()
        
        # Delete the report
        db.session.delete(report)
        db.session.commit()
        
        # Regenerate diet and exercise recommendations from the most recent remaining report
        remaining_report = MedicalReport.query.filter_by(user_id=current_user.id).order_by(MedicalReport.uploaded_at.desc()).first()
        
        if remaining_report:
            # Regenerate recommendations from the most recent report
            extracted_results = ExtractedResult.query.filter_by(report_id=remaining_report.id).all()
            parsed_results = [
                {
                    "test_name": er.test_name,
                    "result": er.result,
                    "unit": er.unit,
                    "reference_range": er.reference_range,
                }
                for er in extracted_results
            ]
            
            # Clear old recommendations and regenerate
            DietRecommendation.query.filter_by(user_id=current_user.id).delete()
            ExerciseRecommendation.query.filter_by(user_id=current_user.id).delete()
            
            if parsed_results and any(item.get("result") and item.get("result") != "Pending review" for item in parsed_results):
                diet_recs = generate_diet_recommendations(parsed_results, {
                    "full_name": current_user.full_name,
                    "age": 30,
                    "height": current_user.height,
                    "weight": current_user.weight,
                    "gender": current_user.gender,
                })
                for item in diet_recs:
                    db.session.add(DietRecommendation(
                        user_id=current_user.id,
                        meal_type=item.get("meal_type", "General"),
                        title=item.get("title", "Healthy choice"),
                        description=item.get("description", "Follow a balanced meal plan."),
                    ))
                
                exercise_recs = generate_exercise_recommendations(parsed_results, {
                    "full_name": current_user.full_name,
                    "age": 30,
                    "height": current_user.height,
                    "weight": current_user.weight,
                    "gender": current_user.gender,
                })
                for item in exercise_recs:
                    db.session.add(ExerciseRecommendation(
                        user_id=current_user.id,
                        activity=item.get("activity", "Exercise"),
                        description=item.get("description", "A simple activity to support health."),
                        duration=item.get("duration", "15 min"),
                    ))
                db.session.commit()
        else:
            # No remaining reports, clear recommendations
            DietRecommendation.query.filter_by(user_id=current_user.id).delete()
            ExerciseRecommendation.query.filter_by(user_id=current_user.id).delete()
            db.session.commit()
        
        flash("Report deleted successfully.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error deleting report: {str(e)}", "danger")
    
    return redirect(url_for("reports.list_reports"))
