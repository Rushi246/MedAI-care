import os
from flask import Flask, redirect, render_template, url_for
from flask_login import current_user

from .config import Config
from .extensions import csrf, db, login_manager, migrate
from .models import User

from .blueprints.auth.routes import auth_bp
from .blueprints.dashboard.routes import dashboard_bp
from .blueprints.reports.routes import reports_bp
from .blueprints.chatbot.routes import chatbot_bp
from .blueprints.diet.routes import diet_bp
from .blueprints.exercise.routes import exercise_bp
from .blueprints.medicines.routes import medicines_bp
from .blueprints.appointments.routes import appointments_bp
from .blueprints.pdf_generator.routes import pdf_generator_bp
from .blueprints.profile.routes import profile_bp


def create_app(config_class=Config):
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_object(config_class)

    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(reports_bp, url_prefix="/reports")
    app.register_blueprint(chatbot_bp, url_prefix="/chatbot")
    app.register_blueprint(diet_bp, url_prefix="/diet")
    app.register_blueprint(exercise_bp, url_prefix="/exercise")
    app.register_blueprint(medicines_bp, url_prefix="/medicines")
    app.register_blueprint(appointments_bp, url_prefix="/appointments")
    app.register_blueprint(pdf_generator_bp, url_prefix="/pdf")
    app.register_blueprint(profile_bp, url_prefix="/profile")

    @app.route("/")
    def home():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard.index"))
        return render_template("index.html")

    @app.context_processor
    def inject_year():
        return {"current_year": 2026}

    with app.app_context():
        db.create_all()

    return app
