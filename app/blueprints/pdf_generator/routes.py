import os
from datetime import datetime
from flask import Blueprint, Response, current_app, render_template, send_file
from flask_login import current_user, login_required
from pathlib import Path

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, Table, TableStyle
except ImportError:  # pragma: no cover
    colors = None
    letter = None
    ParagraphStyle = None
    getSampleStyleSheet = None
    BaseDocTemplate = None
    Frame = None
    PageTemplate = None
    Paragraph = None
    Spacer = None
    Table = None
    TableStyle = None

from app.models import Appointment, DietRecommendation, ExerciseRecommendation, MedicalReport, Medicine

pdf_generator_bp = Blueprint("pdf_generator", __name__)


@pdf_generator_bp.route("/")
@login_required
def index():
    return render_template("pdf_generator/index.html")


@pdf_generator_bp.route("/download")
@login_required
def download():
    latest_report = MedicalReport.query.filter_by(user_id=current_user.id).order_by(MedicalReport.uploaded_at.desc()).first()
    medicines = Medicine.query.filter_by(user_id=current_user.id).order_by(Medicine.created_at.desc()).limit(5).all()
    appointments = Appointment.query.filter_by(user_id=current_user.id).order_by(Appointment.appointment_date.asc()).limit(5).all()
    diet = DietRecommendation.query.filter_by(user_id=current_user.id).order_by(DietRecommendation.created_at.desc()).limit(5).all()
    exercise = ExerciseRecommendation.query.filter_by(user_id=current_user.id).order_by(ExerciseRecommendation.created_at.desc()).limit(5).all()

    output_dir = Path(current_app.root_path) / "static" / "generated"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"health_summary_{current_user.id}.pdf"

    if BaseDocTemplate is not None and Paragraph is not None and Table is not None:
        title_style = ParagraphStyle(
            name="Title",
            fontName="Helvetica-Bold",
            fontSize=26,
            leading=30,
            textColor=colors.HexColor("#155D3F"),
            alignment=1,
            spaceAfter=16,
        )
        heading_style = ParagraphStyle(
            name="Heading2",
            fontName="Helvetica-Bold",
            fontSize=14,
            leading=18,
            textColor=colors.HexColor("#1F724F"),
            spaceBefore=10,
            spaceAfter=6,
        )
        body_style = ParagraphStyle(
            name="BodyText",
            fontName="Helvetica",
            fontSize=11,
            leading=16,
            textColor=colors.HexColor("#2B3A33"),
        )
        label_style = ParagraphStyle(
            name="Label",
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=colors.HexColor("#155D3F"),
        )

        frame = Frame(
            36,
            36,
            letter[0] - 72,
            letter[1] - 72,
            leftPadding=0,
            bottomPadding=0,
            rightPadding=0,
            topPadding=40,
        )

        def draw_border(canvas, doc):
            canvas.saveState()
            canvas.setStrokeColor(colors.HexColor("#1F724F"))
            canvas.setLineWidth(2)
            canvas.rect(30, 30, letter[0] - 60, letter[1] - 60)
            canvas.setFillColor(colors.HexColor("#1F724F"))
            canvas.rect(30, letter[1] - 60, letter[0] - 60, 24, fill=1, stroke=0)
            canvas.setFillColor(colors.white)
            canvas.setFont("Helvetica-Bold", 10)
            canvas.drawString(40, letter[1] - 49, "AI Health Companion")
            canvas.setFont("Helvetica", 8)
            canvas.drawString(40, letter[1] - 61, f"Generated on {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}")
            canvas.restoreState()

        doc = BaseDocTemplate(str(output_path), pagesize=letter, title="AI Health Companion Summary")
        template = PageTemplate(id="main", frames=[frame], onPage=draw_border)
        doc.addPageTemplates([template])

        story = []
        story.append(Paragraph("AI Health Companion Summary", title_style))
        story.append(Paragraph("A polished health overview powered by your AI Health Companion.", body_style))
        story.append(Spacer(1, 18))

        info_data = [
            [Paragraph("Patient", label_style), Paragraph(current_user.full_name, body_style)],
            [Paragraph("Email", label_style), Paragraph(current_user.email, body_style)],
            [Paragraph("BMI", label_style), Paragraph(str(current_user.bmi or "N/A"), body_style)],
        ]
        info_table = Table(info_data, colWidths=[90, 360], hAlign="LEFT")
        info_table.setStyle(
            TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
            ])
        )
        story.append(info_table)
        story.append(Spacer(1, 18))

        story.append(Paragraph("Latest AI Report Summary", heading_style))
        story.append(Paragraph(latest_report.ai_summary or "No summary available", body_style))
        story.append(Spacer(1, 14))

        if medicines:
            story.append(Paragraph("Recent Medicine Schedule", heading_style))
            medicine_data = [[Paragraph("Medicine", label_style), Paragraph("Dosage", label_style)]]
            for medicine in medicines:
                medicine_data.append([Paragraph(medicine.name, body_style), Paragraph(medicine.dosage, body_style)])
            medicine_table = Table(medicine_data, colWidths=[250, 200], hAlign="LEFT")
            medicine_table.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D7EFDE")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#155D3F")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B7C9DC")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ])
            )
            story.append(medicine_table)
            story.append(Spacer(1, 14))

        if appointments:
            story.append(Paragraph("Upcoming Appointments", heading_style))
            appointment_data = [[Paragraph("Doctor", label_style), Paragraph("Hospital", label_style), Paragraph("Date", label_style)]]
            for appointment in appointments:
                appointment_data.append([
                    Paragraph(appointment.doctor_name, body_style),
                    Paragraph(appointment.hospital, body_style),
                    Paragraph(appointment.appointment_date, body_style),
                ])
            appointment_table = Table(appointment_data, colWidths=[170, 170, 110], hAlign="LEFT")
            appointment_table.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D7EFDE")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#155D3F")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B7C9DC")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ])
            )
            story.append(appointment_table)
            story.append(Spacer(1, 14))

        if diet:
            story.append(Paragraph("Diet Recommendations", heading_style))
            for item in diet:
                story.append(Paragraph(f"• {item.title}: {item.description}", body_style))
            story.append(Spacer(1, 10))

        if exercise:
            story.append(Paragraph("Exercise Guidance", heading_style))
            for item in exercise:
                story.append(Paragraph(f"• {item.activity}: {item.description}", body_style))
            story.append(Spacer(1, 10))

        story.append(Paragraph("AI Health Companion delivers a clear, clinically-inspired overview to support patient wellness.", ParagraphStyle(
            name="Footer", fontName="Helvetica-Oblique", fontSize=9, leading=12, textColor=colors.HexColor("#197A57"), alignment=1
        )))

        doc.build(story)
    else:
        output_path.write_text("AI Health Companion Summary\n\nPatient details placeholder", encoding="utf-8")

    return send_file(output_path, as_attachment=True, download_name="health_summary.pdf")
