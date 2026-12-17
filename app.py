import os, secrets, sqlite3
from pathlib import Path
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "site.db"
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", secrets.token_hex(32))
SITE_TOKEN = os.environ.get("SITE_TOKEN", "nasenka-" + secrets.token_urlsafe(12))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "change-this-password")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS choices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            choice TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS photos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            caption TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS compliments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS dishes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            section TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS venues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            address TEXT DEFAULT '',
            link TEXT DEFAULT ''
        );
        """)
        if con.execute("SELECT COUNT(*) FROM compliments").fetchone()[0] == 0:
            con.executemany("INSERT INTO compliments(message) VALUES (?)", [
                ("У тебя самая красивая улыбка на свете.",),
                ("Рядом с тобой даже обычный день становится особенным.",),
                ("Мне невероятно повезло, что ты есть в моей жизни.",),
                ("Ты прекрасна — и внешне, и всем, что у тебя внутри.",),
                ("Я выбирал бы тебя снова и снова.",),
            ])
        if con.execute("SELECT COUNT(*) FROM activities").fetchone()[0] == 0:
            con.executemany("INSERT INTO activities(title, description) VALUES (?,?)", [
                ("Прогулка по вечернему Минску", "Красивые улицы, огни города и время только для нас."),
                ("Кино вдвоём", "Выберем фильм, возьмём вкусности и устроимся поудобнее."),
                ("Уютный вечер дома", "Любимый фильм, разговоры и объятия."),
                ("Свидание-сюрприз", "Я всё подготовлю, а тебе останется только быть рядом."),
                ("Свой вариант", "Предложи то, чего тебе сегодня особенно хочется."),
            ])
        if con.execute("SELECT COUNT(*) FROM dishes").fetchone()[0] == 0:
            con.executemany("INSERT INTO dishes(section,title,description) VALUES (?,?,?)", [
                ("Закуски", "Брускетты", "Хрустящий хлеб и нежная начинка."),
                ("Основное", "Паста", "Вкусный ужин, который можно разделить на двоих."),
                ("Основное", "Пицца", "Выберем любимую начинку вместе."),
                ("Десерт", "Чизкейк", "Немного сладкого для самого приятного вечера."),
                ("Напитки", "Чай или лимонад", "То, что захочется именно сегодня."),
            ])
        if con.execute("SELECT COUNT(*) FROM venues").fetchone()[0] == 0:
            con.executemany("INSERT INTO venues(title,description,address,link) VALUES (?,?,?,?)", [
                ("Ресторан, который выберем вместе", "Добавь сюда любимое или новое место в Минске.", "Минск", ""),
                ("Уютная кофейня", "Для десерта, кофе и долгих разговоров.", "Минск", ""),
                ("Место-сюрприз", "Оставим выбор за мной — пусть будет маленькая интрига.", "Минск", ""),
            ])

def secret_required(fn):
    @wraps(fn)
    def wrapper(token, *args, **kwargs):
        if not secrets.compare_digest(token, SITE_TOKEN):
            abort(404)
        return fn(token, *args, **kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper

@app.route("/")
def home():
    return render_template("landing.html")

@app.route("/s/<token>")
@secret_required
def surprise(token):
    with db() as con:
        activities = con.execute("SELECT * FROM activities ORDER BY id").fetchall()
        compliments = con.execute("SELECT * FROM compliments ORDER BY id").fetchall()
        dishes = con.execute("SELECT * FROM dishes ORDER BY id").fetchall()
        venues = con.execute("SELECT * FROM venues ORDER BY id").fetchall()
        photos = con.execute("SELECT * FROM photos ORDER BY id DESC").fetchall()
    grouped = {}
    for dish in dishes:
        grouped.setdefault(dish["section"], []).append(dish)
    return render_template("surprise.html", token=token, activities=activities,
                           compliments=compliments, grouped=grouped, venues=venues, photos=photos)

@app.post("/s/<token>/choose")
@secret_required
def choose(token):
    category = request.form.get("category", "")
    choice = request.form.get("choice", "").strip()
    if category not in {"Досуг", "Ужин", "Заведение"} or not choice:
        abort(400)
    with db() as con:
        con.execute("INSERT INTO choices(category,choice) VALUES (?,?)", (category, choice[:300]))
    flash("Выбор сохранён ❤️")
    return redirect(url_for("surprise", token=token) + "#thanks")

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if secrets.compare_digest(request.form.get("password", ""), ADMIN_PASSWORD):
            session["admin"] = True
            return redirect(url_for("admin"))
        flash("Неверный пароль.")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin():
    with db() as con:
        choices = con.execute("SELECT * FROM choices ORDER BY created_at DESC").fetchall()
        photos = con.execute("SELECT * FROM photos ORDER BY id DESC").fetchall()
        compliments = con.execute("SELECT * FROM compliments ORDER BY id").fetchall()
        activities = con.execute("SELECT * FROM activities ORDER BY id").fetchall()
        dishes = con.execute("SELECT * FROM dishes ORDER BY id").fetchall()
        venues = con.execute("SELECT * FROM venues ORDER BY id").fetchall()
    return render_template("admin.html", choices=choices, photos=photos, compliments=compliments,
                           activities=activities, dishes=dishes, venues=venues, site_token=SITE_TOKEN)

@app.post("/admin/add/<kind>")
@admin_required
def add_item(kind):
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    if not title:
        flash("Заполни название.")
        return redirect(url_for("admin"))
    with db() as con:
        if kind == "compliment":
            con.execute("INSERT INTO compliments(message) VALUES (?)", (title,))
        elif kind == "activity":
            con.execute("INSERT INTO activities(title,description) VALUES (?,?)", (title, description))
        elif kind == "dish":
            con.execute("INSERT INTO dishes(section,title,description) VALUES (?,?,?)",
                        (request.form.get("section", "Основное"), title, description))
        elif kind == "venue":
            con.execute("INSERT INTO venues(title,description,address,link) VALUES (?,?,?,?)",
                        (title, description, request.form.get("address",""), request.form.get("link","")))
        else:
            abort(404)
    flash("Добавлено!")
    return redirect(url_for("admin"))

@app.post("/admin/delete/<kind>/<int:item_id>")
@admin_required
def delete_item(kind, item_id):
    tables = {"compliment": ("compliments","id"), "activity": ("activities","id"),
              "dish": ("dishes","id"), "venue": ("venues","id")}
    if kind not in tables:
        abort(404)
    table, key = tables[kind]
    with db() as con:
        con.execute(f"DELETE FROM {table} WHERE {key}=?", (item_id,))
    return redirect(url_for("admin"))

@app.post("/admin/upload")
@admin_required
def upload():
    file = request.files.get("photo")
    caption = request.form.get("caption", "").strip()
    if not file or not file.filename:
        flash("Выбери фотографию.")
        return redirect(url_for("admin"))
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        flash("Поддерживаются JPG, PNG, GIF и WEBP.")
        return redirect(url_for("admin"))
    filename = secure_filename(secrets.token_hex(8) + "." + ext)
    file.save(UPLOAD_DIR / filename)
    with db() as con:
        con.execute("INSERT INTO photos(filename,caption) VALUES (?,?)", (filename, caption))
    flash("Фотография добавлена ❤️")
    return redirect(url_for("admin"))

@app.post("/admin/photo/delete/<int:photo_id>")
@admin_required
def delete_photo(photo_id):
    with db() as con:
        photo = con.execute("SELECT filename FROM photos WHERE id=?", (photo_id,)).fetchone()
        if photo:
            path = UPLOAD_DIR / photo["filename"]
            if path.exists():
                path.unlink()
            con.execute("DELETE FROM photos WHERE id=?", (photo_id,))
    return redirect(url_for("admin"))

init_db()
if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)