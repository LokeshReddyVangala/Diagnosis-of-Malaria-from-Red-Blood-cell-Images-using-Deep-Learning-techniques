from __future__ import division, print_function
# coding=utf-8

import os
import re
import sqlite3

import numpy as np
from flask import Flask, redirect, url_for, request, render_template, session, flash
from werkzeug.utils import secure_filename

# ML / Keras
from keras.models import load_model
from keras.preprocessing.image import load_img, img_to_array
from keras import backend as K

# ---------------- Flask app setup ----------------
app = Flask(__name__)
# Set a proper secret key in production via environment variable
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-key-change-me")

UPLOAD_FOLDER = 'static/uploads/'
ALLOWED_EXTENSIONS = set(['png', 'jpg', 'jpeg'])
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# ---------------- Keras metrics ----------------
def recall_m(y_true, y_pred):
    true_positives = K.sum(K.round(K.clip(y_true * y_pred, 0, 1)))
    possible_positives = K.sum(K.round(K.clip(y_true, 0, 1)))
    recall = true_positives / (possible_positives + K.epsilon())
    return recall

def precision_m(y_true, y_pred):
    true_positives = K.sum(K.round(K.clip(y_true * y_pred, 0, 1)))
    predicted_positives = K.sum(K.round(K.clip(y_pred, 0, 1)))
    precision = true_positives / (predicted_positives + K.epsilon())
    return precision

def f1_m(y_true, y_pred):
    precision = precision_m(y_true, y_pred)
    recall = recall_m(y_true, y_pred)
    return 2 * ((precision * recall) / (precision + recall + K.epsilon()))

# ---------------- Load ML model ----------------
model_path2 = 'model.h5'  # Ensure model.h5 exists in the app directory
CTS = load_model(
    model_path2,
    custom_objects={'f1_score': f1_m, 'precision_score': precision_m, 'recall_score': recall_m},
    compile=False
)

# ---------------- Helpers ----------------
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def init_db():
    """Create database and table if they do not exist."""
    con = sqlite3.connect('signup.db')
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS info (
            user TEXT PRIMARY KEY,
            email TEXT NOT NULL,
            password TEXT NOT NULL,
            mobile TEXT,
            name TEXT
        )
    """)
    con.commit()
    con.close()

def user_exists(username):
    con = sqlite3.connect('signup.db')
    cur = con.cursor()
    cur.execute("SELECT 1 FROM info WHERE user = ?", (username,))
    row = cur.fetchone()
    con.close()
    return row is not None

def create_user(username, email, password, mobile, name):
    con = sqlite3.connect('signup.db')
    cur = con.cursor()
    cur.execute(
        "INSERT INTO info (user, email, password, mobile, name) VALUES (?, ?, ?, ?, ?)",
        (username, email, password, mobile, name)
    )
    con.commit()
    con.close()

def verify_credentials(username, password):
    con = sqlite3.connect('signup.db')
    cur = con.cursor()
    cur.execute("SELECT user FROM info WHERE user = ? AND password = ?", (username, password))
    row = cur.fetchone()
    con.close()
    return row is not None

def model_predict2(image_path, model):
    image = load_img(image_path, target_size=(128, 128))
    image = img_to_array(image)
    image = image / 255.0
    image = np.expand_dims(image, axis=0)
    result = np.argmax(model.predict(image))
    if result == 0:
        return "Parasitized", "result.html"
    elif result == 1:
        return "Uninfected", "result.html"
    else:
        return "Unknown", "result.html"

# ---------------- Routes ----------------
@app.route("/about")
def about():
    return render_template("about.html")

@app.route('/')
@app.route('/home')
def home():
    return render_template('home.html')

@app.route('/logon', methods=['GET'])
def logon():
    # Renders signup form
    return render_template('signup.html')

@app.route('/login', methods=['GET'])
def login():
    # Renders signin form
    return render_template('signin.html')

@app.route('/index')
def index():
    return render_template('index.html')

@app.route('/predict2', methods=['POST'])
def predict2():
    # File upload for ML prediction
    if 'file' not in request.files:
        flash("No file part")
        return redirect(url_for('index'))
    file = request.files['file']
    if file.filename == '':
        flash("No selected file")
        return redirect(url_for('index'))
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        file_path = os.path.join(UPLOAD_FOLDER, filename)
        file.save(file_path)
        pred, output_page = model_predict2(file_path, CTS)
        return render_template(output_page, pred_output=pred, img_src=os.path.join(UPLOAD_FOLDER, filename))
    flash("Invalid file type. Allowed: png, jpg, jpeg")
    return redirect(url_for('index'))

# -------- Signup WITHOUT OTP --------
# Allows both GET and POST to avoid Method Not Allowed with legacy templates.
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form.get('user', '').strip()
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip()
        mobile = request.form.get('mobile', '').strip()
        password = request.form.get('password', '').strip()
    else:  # GET (legacy) using query params or direct visit
        username = request.args.get('user', '').strip()
        name = request.args.get('name', '').strip()
        email = request.args.get('email', '').strip()
        mobile = request.args.get('mobile', '').strip()
        password = request.args.get('password', '').strip()
        # If no params provided on GET, just show the form
        if not (username or email or password):
            return render_template("signup.html")

    # Basic validations
    if not username or not email or not password:
        return render_template("signup.html", error="Username, email, and password are required.")
    if not re.match(r"[^@]+@[^@]+\.[^@]+", email):
        return render_template("signup.html", error="Enter a valid email address.")
    if user_exists(username):
        return render_template("signup.html", error="Username already exists. Choose another.")

    try:
        create_user(username, email, password, mobile, name)
    except sqlite3.IntegrityError:
        return render_template("signup.html", error="Username already exists. Choose another.")
    except Exception:
        return render_template("signup.html", error="Could not create account. Please try again.")

    # After successful signup, show signin page
    return render_template("signin.html", info="Signup successful. Please sign in.")

# -------- Signin --------
# Allows both GET and POST to avoid Method Not Allowed with legacy templates.
@app.route("/signin", methods=["GET", "POST"])
def signin():
    if request.method == "POST":
        username = request.form.get('user', '').strip()
        password = request.form.get('password', '').strip()
    else:  # GET (legacy) using query params or direct visit
        username = request.args.get('user', '').strip()
        password = request.args.get('password', '').strip()
        # If visiting without credentials, render the signin form
        if not username and not password:
            return render_template("signin.html")

    if not username or not password:
        return render_template("signin.html", error="Enter username and password.")

    if verify_credentials(username, password):
        session['user'] = username
        return render_template("index.html", info=f"Welcome {username}!")
    else:
        return render_template("signin.html", error="Invalid credentials.")

@app.route("/notebook")
def notebook1():
    return render_template("Notebook.html")

# Initialize DB on startup
init_db()

if __name__ == '__main__':
    # Run the app (use a WSGI server in production)
    app.run(debug=False)
