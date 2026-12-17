
import os
import sqlite3
import smtplib
import uuid

from pathlib import Path
from email.message import EmailMessage

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash
)

from werkzeug.utils import secure_filename
from dotenv import load_dotenv


# ==========================================
# 1. CONFIGURATION DU PROJET
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

INSTANCE_DIR = BASE_DIR / "instance"
UPLOAD_DIR = INSTANCE_DIR / "uploads"

INSTANCE_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(exist_ok=True)

app = Flask(__name__)

app.secret_key = os.getenv(
    "SECRET_KEY",
    "cle-temporaire-pour-test-local"
)

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

DB_PATH = INSTANCE_DIR / "recrutement.db"


# ==========================================
# 2. TYPES DE FICHIERS AUTORISES
# ==========================================

ALLOWED_CV = {"pdf"}

ALLOWED_PHOTO = {"jpg", "jpeg", "png"}


def extension_autorisee(filename, extensions):
    if "." not in filename:
        return False

    extension = filename.rsplit(".", 1)[1].lower()

    return extension in extensions


# ==========================================
# 3. CONNEXION A LA BASE DE DONNEES
# ==========================================

def get_db_connection():

    conn = sqlite3.connect(DB_PATH)

    conn.row_factory = sqlite3.Row

    return conn


# ==========================================
# 4. CREATION DE LA TABLE CANDIDAT
# ==========================================

def init_db():

    conn = get_db_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS candidat (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            nom TEXT NOT NULL,

            prenom TEXT NOT NULL,

            email TEXT NOT NULL,

            telephone TEXT,

            poste TEXT NOT NULL,

            presentation TEXT,

            cv_filename TEXT NOT NULL,

            photo_filename TEXT NOT NULL,

            date_candidature TIMESTAMP DEFAULT CURRENT_TIMESTAMP

        )
    """)

    conn.commit()

    conn.close()


# ==========================================
# 5. NOTIFICATION PAR EMAIL
# ==========================================

def envoyer_notification(candidat):

    mail_server = os.getenv("MAIL_SERVER")
    mail_port = os.getenv("MAIL_PORT")
    mail_username = os.getenv("MAIL_USERNAME")
    mail_password = os.getenv("MAIL_PASSWORD")
    mail_recipient = os.getenv("MAIL_RECIPIENT")

    # Si les informations SMTP sont absentes,
    # on ne bloque pas l'enregistrement du candidat.

    if not all([
        mail_server,
        mail_port,
        mail_username,
        mail_password,
        mail_recipient
    ]):
        return

    message = EmailMessage()

    message["Subject"] = "Nouvelle candidature reçue"

    message["From"] = mail_username

    message["To"] = mail_recipient

    message.set_content(f"""
Une nouvelle candidature a été reçue.

Nom : {candidat["nom"]}
Prénom : {candidat["prenom"]}
Email : {candidat["email"]}
Téléphone : {candidat["telephone"]}
Poste : {candidat["poste"]}

Présentation :
{candidat["presentation"]}
""")

    with smtplib.SMTP(
        mail_server,
        int(mail_port)
    ) as serveur:

        serveur.starttls()

        serveur.login(
            mail_username,
            mail_password
        )

        serveur.send_message(message)


# ==========================================
# 6. PAGE PRINCIPALE
# ==========================================

@app.route("/")
def accueil():

    return render_template("index.html")


# ==========================================
# 7. RECEPTION DU FORMULAIRE
# ==========================================

@app.route("/envoyer", methods=["POST"])
def envoyer():

    # Récupération des champs HTML

    nom = request.form.get("nom", "").strip()

    prenom = request.form.get("prenom", "").strip()

    email = request.form.get("email", "").strip()

    telephone = request.form.get("telephone", "").strip()

    poste = request.form.get("poste", "").strip()

    presentation = request.form.get("presentation", "").strip()

    cv = request.files.get("cv")

    photo = request.files.get("photo")


    # Vérification des champs obligatoires

    if not all([nom, prenom, email, poste]):

        flash("Veuillez remplir tous les champs obligatoires.", "error")

        return redirect(url_for("accueil"))


    # Vérification des fichiers

    if not cv or not photo or not cv.filename or not photo.filename:

        flash("Veuillez joindre votre CV et votre photo.", "error")

        return redirect(url_for("accueil"))


    if not extension_autorisee(cv.filename, ALLOWED_CV):

        flash("Le CV doit être au format PDF.", "error")

        return redirect(url_for("accueil"))


    if not extension_autorisee(photo.filename, ALLOWED_PHOTO):

        flash("La photo doit être au format JPG, JPEG ou PNG.", "error")

        return redirect(url_for("accueil"))


    # Création de noms de fichiers uniques

    cv_extension = Path(
        secure_filename(cv.filename)
    ).suffix.lower()

    photo_extension = Path(
        secure_filename(photo.filename)
    ).suffix.lower()

    cv_filename = uuid.uuid4().hex + cv_extension

    photo_filename = uuid.uuid4().hex + photo_extension


    cv_path = UPLOAD_DIR / cv_filename

    photo_path = UPLOAD_DIR / photo_filename


    # Informations du candidat

    candidat = {
        "nom": nom,
        "prenom": prenom,
        "email": email,
        "telephone": telephone,
        "poste": poste,
        "presentation": presentation
    }


    # Enregistrement des fichiers et des informations

    try:

        cv.save(cv_path)

        photo.save(photo_path)

        conn = get_db_connection()

        conn.execute("""
            INSERT INTO candidat (
                nom,
                prenom,
                email,
                telephone,
                poste,
                presentation,
                cv_filename,
                photo_filename
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            nom,
            prenom,
            email,
            telephone,
            poste,
            presentation,
            cv_filename,
            photo_filename
        ))

        conn.commit()

        conn.close()


        # Notification facultative par email

        try:

            envoyer_notification(candidat)

        except Exception as erreur_mail:

            app.logger.error(
                "Erreur de notification email : %s",
                erreur_mail
            )


        flash(
            "Votre candidature a été envoyée avec succès !",
            "success"
        )

        return redirect(url_for("accueil"))


    except Exception as erreur:

        app.logger.exception(
            "Erreur lors de l'enregistrement : %s",
            erreur
        )

        # Suppression des fichiers en cas d'échec

        if cv_path.exists():
            cv_path.unlink()

        if photo_path.exists():
            photo_path.unlink()

        flash(
            "Une erreur est survenue. Veuillez réessayer.",
            "error"
        )

        return redirect(url_for("accueil"))


# ==========================================
# 8. GESTION DES FICHIERS TROP VOLUMINEUX
# ==========================================

@app.errorhandler(413)
def fichier_trop_volumineux(erreur):

    flash(
        "Les fichiers envoyés dépassent la limite autorisée de 10 Mo.",
        "error"
    )

    return redirect(url_for("accueil"))


# ==========================================
# 9. LANCEMENT DE L'APPLICATION
# ==========================================

if __name__ == "__main__":

    init_db()

    app.run(debug=True)
