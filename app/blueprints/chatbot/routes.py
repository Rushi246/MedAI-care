from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import (
    ChatHistory,
    DietRecommendation,
    ExerciseRecommendation,
    MedicalReport,
)
from app.services.ai_service import generate_chat_response

chatbot_bp = Blueprint("chatbot", __name__)


# ------------------------------------------
# Serialize report
# ------------------------------------------

def _serialize_report(report):
    return {
        "uploaded_at": report.uploaded_at.strftime("%Y-%m-%d") if report.uploaded_at else "",
        "report_name": report.original_filename or report.report_type,
        "ai_summary": report.ai_summary or "",
        "extracted_results": [
            {
                "test_name": r.test_name,
                "result": r.result,
                "unit": r.unit,
                "reference_range": r.reference_range,
            }
            for r in report.extracted_results
        ],
    }


# ------------------------------------------
# Build context
#
# The chatbot always receives the user's full medical context
# (reports, extracted results, diet/exercise history, chat history).
# This lets it respond naturally to casual chat AND answer health
# questions in the same conversation without needing a separate
# "is this a health question" classifier to gate what data it sees.
# The AI service's system prompt is responsible for deciding when
# to actually use the medical context vs. just chatting normally.
# ------------------------------------------

def _build_chat_context(user_id):

    reports = (
        MedicalReport.query
        .filter_by(user_id=user_id)
        .order_by(MedicalReport.uploaded_at.desc())
        .all()
    )

    latest_report = reports[0] if reports else None

    latest_summary = latest_report.ai_summary if latest_report else ""

    extracted_results = []
    if latest_report:
        extracted_results = [
            {
                "test_name": r.test_name,
                "result": r.result,
                "unit": r.unit,
                "reference_range": r.reference_range,
            }
            for r in latest_report.extracted_results
        ]

    report_history = [_serialize_report(r) for r in reports]

    history = (
        ChatHistory.query
        .filter_by(user_id=user_id)
        .order_by(ChatHistory.created_at.asc())
        .all()
    )

    latest_diet = (
        DietRecommendation.query
        .filter_by(user_id=user_id)
        .order_by(DietRecommendation.created_at.desc())
        .limit(5)
        .all()
    )

    latest_exercise = (
        ExerciseRecommendation.query
        .filter_by(user_id=user_id)
        .order_by(ExerciseRecommendation.created_at.desc())
        .limit(5)
        .all()
    )

    return {
        "history": history,
        "latest_summary": latest_summary,
        "latest_report": latest_report,
        "latest_diet": latest_diet,
        "latest_exercise": latest_exercise,
        "extracted_results": extracted_results,
        "report_history": report_history,
        "chat_history": [
            {
                "role": h.role,
                "message": h.message,
            }
            for h in history
        ],
    }


# ------------------------------------------
# Chat Route
# ------------------------------------------

@chatbot_bp.route("/", methods=["GET", "POST"])
@login_required
def chat():

    context = _build_chat_context(current_user.id)

    if request.method == "POST":

        question = request.form.get("question", "").strip()

        if not question:
            flash("Please enter a question.", "warning")
            return redirect(request.url)

        # Always pass full context. The AI service decides, per-question,
        # whether to lean on the medical data or just chat normally.
        answer = generate_chat_response(
            question=question,
            user_profile={
                "name": current_user.full_name,
                "blood_group": current_user.blood_group,
            },
            latest_summary=context["latest_summary"],
            extracted_results=context["extracted_results"],
            latest_diet=context["latest_diet"],
            latest_exercise=context["latest_exercise"],
            chat_history=context["chat_history"],
            report_history=context["report_history"],
        )

        db.session.add(
            ChatHistory(
                user_id=current_user.id,
                role="user",
                message=question,
            )
        )

        db.session.add(
            ChatHistory(
                user_id=current_user.id,
                role="assistant",
                message=answer,
            )
        )

        db.session.commit()

        return redirect(url_for("chatbot.chat"))

    return render_template(
        "chatbot/chat.html",
        history=context["history"],
        latest_summary=context["latest_summary"],
    )


@chatbot_bp.route("/clear", methods=["POST"])
@login_required
def clear_chat():
    ChatHistory.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    flash("Chat history cleared. Starting a new conversation.", "success")
    return redirect(url_for("chatbot.chat"))