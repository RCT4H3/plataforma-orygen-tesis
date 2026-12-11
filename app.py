import os
import sqlite3
import uuid
import ipaddress
import hmac
from zoneinfo import ZoneInfo
from pathlib import Path

from functools import wraps


from datetime import (
    datetime,
    timedelta,
    timezone
)

from urllib.parse import urlencode

from flask import (
    Flask,
    render_template,
    redirect,
    url_for,
    request,
    flash,
    Response,
    stream_with_context,
    jsonify,
    send_from_directory,
    abort
)

from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    login_required,
    logout_user,
    current_user
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from werkzeug.middleware.proxy_fix import ProxyFix

from mediamtx_client import (
    add_camera_path,
    delete_camera_path,
    sync_cameras,
    get_runtime_path_map,
    test_camera_connection
)

from itsdangerous import (
    URLSafeTimedSerializer,
    BadSignature,
    SignatureExpired
)


import json
import urllib.parse
import urllib.request

from datetime import datetime


# =========================================================
# CONFIGURACIÓN
# =========================================================

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

DATABASE = os.path.join(
    BASE_DIR,
    "database",
    "orygen.db"
)

app = Flask(__name__)



app.wsgi_app = ProxyFix(
    app.wsgi_app,
    x_for=1,
    x_proto=1,
    x_host=1
)

app.config.update(
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    REMEMBER_COOKIE_SECURE=True
)

app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY")

if not app.config["SECRET_KEY"]:
    raise RuntimeError(
        "FLASK_SECRET_KEY no configurado. "
        "Defina la variable de entorno antes de iniciar la aplicación."
    )

stream_token_serializer = (
    URLSafeTimedSerializer(
        app.config["SECRET_KEY"],
        salt="orygen-mediamtx"
    )
)

MEDIAMTX_WEBRTC_URL = "http://127.0.0.1:8889/cam01"
MEDIAMTX_PLAYBACK_URL = "http://127.0.0.1:9996"


PERU_TZ = ZoneInfo(
    "America/Lima"
)

@app.errorhandler(403)
def forbidden(error):
    return render_template("errors/403.html"), 403


@app.errorhandler(404)
def page_not_found(error):
    return render_template("errors/404.html"), 404


@app.errorhandler(500)
def internal_server_error(error):
    return render_template("errors/500.html"), 500

def parse_datetime_utc(
    value
):

    date = datetime.fromisoformat(
        value.replace(
            "Z",
            "+00:00"
        )
    )

    if date.tzinfo is None:

        date = date.replace(
            tzinfo=timezone.utc
        )

    return date


def format_datetime_peru(
    value
):

    date = parse_datetime_utc(
        value
    )

    local_date = (
        date.astimezone(
            PERU_TZ
        )
    )

    return local_date.strftime(
        "%d/%m/%Y %H:%M:%S"
    )


# =========================================================
# FLASK-LOGIN
# =========================================================

login_manager = LoginManager()
login_manager.init_app(app)

login_manager.login_view = "login"
login_manager.login_message = (
    "Debes iniciar sesión para acceder a esta página."
)


# =========================================================
# USUARIO
# =========================================================

class User(UserMixin):

    def __init__(self, user_id, username, role, active=True):

        self.id = str(user_id)
        self.username = username
        self.role = role
        self.active = bool(active)

    @property
    def is_active(self):
        return self.active


# =========================================================
# BASE DE DATOS
# =========================================================

def get_db_connection():

    connection = sqlite3.connect(DATABASE)

    connection.row_factory = sqlite3.Row

    return connection


def get_user_by_id(user_id):

    connection = get_db_connection()

    user = connection.execute(
        """
        SELECT id, username, role, active
        FROM users
        WHERE id = ?
        """,
        (user_id,)
    ).fetchone()

    connection.close()

    if user is None:
        return None

    return User(
        user["id"],
        user["username"],
        user["role"],
        user["active"]
    )


def get_user_by_username(username):

    connection = get_db_connection()

    user = connection.execute(
        """
        SELECT
            id,
            username,
            password_hash,
            role,
            active
        FROM users
        WHERE username = ?
        """,
        (username,)
    ).fetchone()

    connection.close()

    return user


# =========================================================
# CARGA DE USUARIO
# =========================================================

@login_manager.user_loader
def load_user(user_id):

    return get_user_by_id(user_id)


# Si un administrador deshabilita un usuario que ya tenía
# sesión iniciada, se cerrará su sesión en la siguiente petición.
@app.before_request
def check_active_user():

    if (
        current_user.is_authenticated
        and not current_user.is_active
    ):
        logout_user()
        flash("Tu usuario ha sido deshabilitado.")
        return redirect(url_for("login"))


def get_all_cameras():

    connection = get_db_connection()

    cameras = connection.execute(
        """
        SELECT *
        FROM cameras
        ORDER BY id ASC
        """
    ).fetchall()

    connection.close()

    return cameras


def get_active_cameras():

    connection = get_db_connection()

    cameras = connection.execute(
        """
        SELECT *
        FROM cameras
        WHERE active = 1
        ORDER BY id ASC
        """
    ).fetchall()

    connection.close()

    return cameras


def get_camera_by_id(camera_id):

    connection = get_db_connection()

    camera = connection.execute(
        """
        SELECT *
        FROM cameras
        WHERE id = ?
        """,
        (camera_id,)
    ).fetchone()

    connection.close()

    return camera


def get_active_camera_by_path(
    path_name
):

    connection = get_db_connection()

    camera = connection.execute(
        """
        SELECT *
        FROM cameras
        WHERE path_name = ?
          AND active = 1
        """,
        (path_name,)
    ).fetchone()

    connection.close()

    return camera


# =========================================================
# CONTROL DE ROL ADMIN
# =========================================================

def admin_required(view_function):

    @wraps(view_function)
    def wrapped_view(*args, **kwargs):

        if not current_user.is_authenticated:
            return redirect(url_for("login"))

        if current_user.role != "admin":
            abort(403)

        return view_function(*args, **kwargs)

    return wrapped_view


def format_duration(seconds):

    seconds = int(seconds)

    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    seconds = seconds % 60

    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def get_recording_timespans(path_name):

    query = urllib.parse.urlencode({
        "path": path_name
    })

    url = (
        f"{MEDIAMTX_PLAYBACK_URL}/list?"
        f"{query}"
    )

    with urllib.request.urlopen(
        url,
        timeout=5
    ) as response:

        data = json.loads(
            response.read().decode("utf-8")
        )

    recordings = []

    for item in data:

        start = item["start"]
        duration = float(item["duration"])

        try:

            date = datetime.fromisoformat(
                start.replace(
                    "Z",
                    "+00:00"
                )
            )

            local_date = date.astimezone()

            display_start = local_date.strftime(
                "%d/%m/%Y %H:%M:%S"
            )

        except ValueError:

            display_start = start

        recordings.append({
            "start": start,
            "duration": duration,
            "display_start": display_start,
            "display_duration": format_duration(
                duration
            )
        })

    recordings.sort(
        key=lambda item: item["start"],
        reverse=True
    )

    return recordings



# =========================================================
# RUTAS GENERALES
# =========================================================

@app.route("/")
def index():

    if current_user.is_authenticated:
        return redirect(url_for("monitoring"))

    return redirect(url_for("login"))


# =========================================================
# LOGIN
# =========================================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("monitoring"))

    if request.method == "POST":

        username = request.form.get(
            "username",
            ""
        ).strip()

        password = request.form.get(
            "password",
            ""
        )

        user_data = get_user_by_username(username)

        if user_data is None:

            flash("Usuario o contraseña incorrectos.")

            return render_template("login.html")

        if not user_data["active"]:

            flash("El usuario se encuentra deshabilitado.")

            return render_template("login.html")

        if not check_password_hash(
            user_data["password_hash"],
            password
        ):

            flash("Usuario o contraseña incorrectos.")

            return render_template("login.html")

        user = User(
            user_data["id"],
            user_data["username"],
            user_data["role"],
            user_data["active"]
        )

        login_user(user)

        return redirect(url_for("monitoring"))

    return render_template("login.html")


# =========================================================
# MONITOREO
# =========================================================

@app.route("/monitoring")
@login_required
def monitoring():

    return render_template(
        "monitoring.html"
    )

@app.route("/api/cameras")
@login_required
def api_cameras():

    cameras = get_active_cameras()

    try:

        runtime_paths = (
            get_runtime_path_map()
        )

    except Exception as error:

        print(
            "ADVERTENCIA consultando "
            "estado de MediaMTX:"
        )

        print(error)

        runtime_paths = None


    camera_list = []


    for camera in cameras:

        if runtime_paths is None:

            status = "unknown"

        elif runtime_paths.get(
            camera["path_name"],
            False
        ):

            status = "online"

        else:

            status = "offline"


        camera_list.append({

            "id":
                camera["id"],

            "name":
                camera["name"],

            "path_name":
                camera["path_name"],

            "status":
                status

        })


    return jsonify(
        camera_list
    )

# =========================================================
# ADMINISTRACIÓN DE USUARIOS
# =========================================================

@app.route("/users")
@login_required
@admin_required
def users():

    connection = get_db_connection()

    users_list = connection.execute(
        """
        SELECT
            id,
            username,
            role,
            active
        FROM users
        ORDER BY id ASC
        """
    ).fetchall()

    connection.close()

    return render_template(
        "users.html",
        users=users_list
    )


# ---------------------------------------------------------
# CREAR USUARIO
# ---------------------------------------------------------

@app.route("/users/create", methods=["POST"])
@login_required
@admin_required
def create_user():

    username = request.form.get(
        "username",
        ""
    ).strip()

    password = request.form.get(
        "password",
        ""
    )

    role = request.form.get(
        "role",
        ""
    )

    valid_roles = [
        "admin",
        "operator",
        "viewer"
    ]

    if not username:

        flash("Debes ingresar un nombre de usuario.")
        return redirect(url_for("users"))

    if len(password) < 8:

        flash(
            "La contraseña debe tener "
            "al menos 8 caracteres."
        )

        return redirect(url_for("users"))

    if role not in valid_roles:

        flash("Rol no válido.")
        return redirect(url_for("users"))

    password_hash = generate_password_hash(
        password
    )

    connection = get_db_connection()

    try:

        connection.execute(
            """
            INSERT INTO users (
                username,
                password_hash,
                role,
                active
            )
            VALUES (?, ?, ?, 1)
            """,
            (
                username,
                password_hash,
                role
            )
        )

        connection.commit()

        flash(
            f"Usuario '{username}' "
            "creado correctamente."
        )

    except sqlite3.IntegrityError:

        flash(
            f"El usuario '{username}' "
            "ya existe."
        )

    finally:

        connection.close()

    return redirect(url_for("users"))


# ---------------------------------------------------------
# HABILITAR / DESHABILITAR
# ---------------------------------------------------------

@app.route(
    "/users/<int:user_id>/toggle",
    methods=["POST"]
)
@login_required
@admin_required
def toggle_user(user_id):

    if str(user_id) == current_user.id:

        flash(
            "No puedes deshabilitar "
            "tu propia cuenta."
        )

        return redirect(url_for("users"))

    connection = get_db_connection()

    user = connection.execute(
        """
        SELECT id, username, active
        FROM users
        WHERE id = ?
        """,
        (user_id,)
    ).fetchone()

    if user is None:

        connection.close()

        flash("Usuario no encontrado.")

        return redirect(url_for("users"))

    new_state = 0 if user["active"] else 1

    connection.execute(
        """
        UPDATE users
        SET active = ?
        WHERE id = ?
        """,
        (
            new_state,
            user_id
        )
    )

    connection.commit()
    connection.close()

    status_text = (
        "habilitado"
        if new_state
        else "deshabilitado"
    )

    flash(
        f"Usuario '{user['username']}' "
        f"{status_text}."
    )

    return redirect(url_for("users"))


# ---------------------------------------------------------
# CAMBIAR ROL
# ---------------------------------------------------------

@app.route(
    "/users/<int:user_id>/role",
    methods=["POST"]
)
@login_required
@admin_required
def change_role(user_id):

    new_role = request.form.get(
        "role",
        ""
    )

    valid_roles = [
        "admin",
        "operator",
        "viewer"
    ]

    if new_role not in valid_roles:

        flash("Rol no válido.")

        return redirect(url_for("users"))

    if str(user_id) == current_user.id:

        flash(
            "No puedes modificar "
            "tu propio rol."
        )

        return redirect(url_for("users"))

    connection = get_db_connection()

    connection.execute(
        """
        UPDATE users
        SET role = ?
        WHERE id = ?
        """,
        (
            new_role,
            user_id
        )
    )

    connection.commit()
    connection.close()

    flash("Rol actualizado correctamente.")

    return redirect(url_for("users"))


# ---------------------------------------------------------
# CAMBIAR CONTRASEÑA
# ---------------------------------------------------------

@app.route(
    "/users/<int:user_id>/password",
    methods=["POST"]
)
@login_required
@admin_required
def change_password(user_id):

    new_password = request.form.get(
        "password",
        ""
    )

    if len(new_password) < 8:

        flash(
            "La nueva contraseña debe tener "
            "al menos 8 caracteres."
        )

        return redirect(url_for("users"))

    password_hash = generate_password_hash(
        new_password
    )

    connection = get_db_connection()

    connection.execute(
        """
        UPDATE users
        SET password_hash = ?
        WHERE id = ?
        """,
        (
            password_hash,
            user_id
        )
    )

    connection.commit()
    connection.close()

    flash("Contraseña actualizada correctamente.")

    return redirect(url_for("users"))


@app.route("/recordings")
@login_required
def recordings():

    cameras_list = get_active_cameras()

    selected_camera_id = request.args.get(
        "camera_id",
        type=int
    )

    selected_camera = None


    # Si existen cámaras pero no se seleccionó
    # ninguna, usar la primera.
    if cameras_list:

        if selected_camera_id is None:

            selected_camera = cameras_list[0]

            selected_camera_id = (
                selected_camera["id"]
            )

        else:

            selected_camera = next(
                (
                    camera
                    for camera in cameras_list
                    if camera["id"]
                    == selected_camera_id
                ),
                None
            )


    recordings_list = []


    if selected_camera:

        try:

            recordings_list = (
                get_recording_timespans(
                    selected_camera[
                        "path_name"
                    ]
                )
            )

        except Exception as error:

            print(
                "Error consultando grabaciones:",
                error
            )

            flash(
                "No fue posible consultar "
                "las grabaciones de esta cámara."
            )


    selected_start = request.args.get(
        "start"
    )

    selected_duration = request.args.get(
        "duration",
        type=float
    )


    play_url = None


    if (
        selected_camera
        and selected_start
        and selected_duration
        and selected_duration > 0
    ):

        selected_duration = min(
            selected_duration,
            3600
        )

        play_url = url_for(
            "play_recording",
            camera_id=selected_camera["id"],
            start=selected_start,
            duration=selected_duration
        )


    return render_template(
        "recordings.html",

        cameras=cameras_list,

        selected_camera=selected_camera,

        recordings=recordings_list,

        play_url=play_url,

        selected_start=selected_start,

        selected_duration=selected_duration
    )

@app.route("/recordings/play")
@login_required
def play_recording():

    camera_id = request.args.get(
        "camera_id",
        type=int
    )

    start = request.args.get(
        "start"
    )

    duration = request.args.get(
        "duration",
        type=float
    )


    if (
        camera_id is None
        or not start
        or duration is None
        or duration <= 0
    ):

        return (
            "Parámetros de grabación inválidos.",
            400
        )


    camera = get_camera_by_id(
        camera_id
    )


    if (
        camera is None
        or not camera["active"]
    ):

        return (
            "Cámara no encontrada.",
            404
        )


    duration = min(
        duration,
        3600
    )


    query = urllib.parse.urlencode({

        "path":
            camera["path_name"],

        "start":
            start,

        "duration":
            duration,

        "format":
            "mp4"
    })


    url = (
        f"{MEDIAMTX_PLAYBACK_URL}/get?"
        f"{query}"
    )


    try:

        upstream = urllib.request.urlopen(
            url,
            timeout=10
        )

    except Exception as error:

        print(
            "Error reproduciendo grabación:",
            error
        )

        return (
            "No fue posible recuperar "
            "la grabación.",
            502
        )


    def generate():

        try:

            while True:

                chunk = upstream.read(
                    64 * 1024
                )

                if not chunk:
                    break

                yield chunk

        finally:

            upstream.close()


    return Response(
        stream_with_context(
            generate()
        ),
        content_type="video/mp4"
    )

@app.route("/cameras")
@login_required
@admin_required
def cameras():

    cameras_db = (
        get_all_cameras()
    )


    try:

        runtime_paths = (
            get_runtime_path_map()
        )

    except Exception:

        runtime_paths = None


    cameras_list = []


    for camera in cameras_db:

        item = dict(
            camera
        )


        if not camera["active"]:

            item["status"] = (
                "disabled"
            )


        elif runtime_paths is None:

            item["status"] = (
                "unknown"
            )


        elif runtime_paths.get(
            camera["path_name"],
            False
        ):

            item["status"] = (
                "online"
            )


        else:

            item["status"] = (
                "offline"
            )


        cameras_list.append(
            item
        )


    return render_template(
        "cameras.html",
        cameras=cameras_list
    )

@app.route(
    "/cameras/create",
    methods=["POST"]
)
@login_required
@admin_required
def create_camera():

    name = request.form.get(
        "name",
        ""
    ).strip()

    ip_address = request.form.get(
        "ip_address",
        ""
    ).strip()

    rtsp_port = request.form.get(
        "rtsp_port",
        554,
        type=int
    )

    rtsp_path = request.form.get(
        "rtsp_path",
        ""
    ).strip()

    username = request.form.get(
        "username",
        ""
    ).strip()

    password = request.form.get(
        "password",
        ""
    )


    if (
        not name
        or not ip_address
        or not rtsp_path
    ):

        flash(
            "Nombre, IP y ruta RTSP "
            "son obligatorios."
        )

        return redirect(
            url_for("cameras")
        )


    path_name = (
        "orygen_cam_"
        + uuid.uuid4().hex[:8]
    )


    try:

        ipaddress.ip_address(
            ip_address
        )

    except ValueError:

        flash(
            "La dirección IP no es válida."
        )

        return redirect(
            url_for("cameras")
        )


    if (
        rtsp_port < 1
        or rtsp_port > 65535
    ):

        flash(
            "El puerto RTSP no es válido."
        )

        return redirect(
            url_for("cameras")
        )


    rtsp_path = (
        normalize_rtsp_path(
            rtsp_path
        )
    )


    if camera_duplicate_exists(
        ip_address,
        rtsp_port,
        rtsp_path
    ):

        flash(
            "Ya existe una cámara registrada "
            "con esa IP, puerto y ruta RTSP."
        )

        return redirect(
            url_for("cameras")
        )

    connection = get_db_connection()

    cursor = connection.execute(
        """
        INSERT INTO cameras (
            name,
            path_name,
            ip_address,
            rtsp_port,
            rtsp_path,
            username,
            password,
            active
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, 1)
        """,
        (
            name,
            path_name,
            ip_address,
            rtsp_port,
            rtsp_path,
            username,
            password
        )
    )

    connection.commit()

    camera_id = cursor.lastrowid

    connection.close()


    camera = get_camera_by_id(
        camera_id
    )


    try:

        add_camera_path(camera)

    except Exception as error:

        # Si MediaMTX falla, dejamos
        # la cámara registrada pero
        # deshabilitada.

        connection = get_db_connection()

        connection.execute(
            """
            UPDATE cameras
            SET active = 0
            WHERE id = ?
            """,
            (camera_id,)
        )

        connection.commit()
        connection.close()

        flash(
            "La cámara fue registrada, "
            "pero MediaMTX no pudo "
            f"activarla: {error}"
        )

        return redirect(
            url_for("cameras")
        )


    flash(
        f"Cámara '{name}' "
        "agregada correctamente."
    )

    return redirect(
        url_for("cameras")
    )


@app.route(
    "/cameras/<int:camera_id>/edit",
    methods=["GET", "POST"]
)
@login_required
@admin_required
def edit_camera(camera_id):
    camera = get_camera_by_id(camera_id)
    if camera is None:

        flash(
            "Cámara no encontrada."
        )

        return redirect(
            url_for("cameras")
        )


    if request.method == "GET":

        return render_template(
            "camera_edit.html",
            camera=camera
        )


    name = request.form.get(
        "name",
        ""
    ).strip()

    ip_address = request.form.get(
        "ip_address",
        ""
    ).strip()

    rtsp_port = request.form.get(
        "rtsp_port",
        554,
        type=int
    )

    rtsp_path = (
        normalize_rtsp_path(
            request.form.get(
                "rtsp_path",
                ""
            )
        )
    )

    username = request.form.get(
        "username",
        ""
    ).strip()

    password = request.form.get(
        "password",
        ""
    )


    if not password:

        password = (
            camera["password"]
        )


    try:

        ipaddress.ip_address(
            ip_address
        )

    except ValueError:

        flash(
            "Dirección IP inválida."
        )

        return redirect(
            url_for(
                "edit_camera",
                camera_id=camera_id
            )
        )


    if camera_duplicate_exists(
        ip_address,
        rtsp_port,
        rtsp_path,
        exclude_id=camera_id
    ):

        flash(
            "Ya existe otra cámara "
            "con esa dirección RTSP."
        )

        return redirect(
            url_for(
                "edit_camera",
                camera_id=camera_id
            )
        )


    old_camera = dict(
        camera
    )


    updated_camera = {
        "id":
            camera_id,

        "name":
            name,

        "path_name":
            camera["path_name"],

        "ip_address":
            ip_address,

        "rtsp_port":
            rtsp_port,

        "rtsp_path":
            rtsp_path,

        "username":
            username,

        "password":
            password,

        "active":
            camera["active"]
    }

    if camera["active"]:

        try:

            delete_camera_path(
                camera["path_name"]
            )

            add_camera_path(
                updated_camera
            )

        except Exception as error:

            try:

                add_camera_path(
                    old_camera
                )

            except Exception:

                pass


            flash(
                "No fue posible actualizar "
                f"MediaMTX: {error}"
            )

            return redirect(
                url_for(
                    "edit_camera",
                    camera_id=camera_id
                )
            )


    connection = (
        get_db_connection()
    )


    connection.execute(
        """
        UPDATE cameras

        SET name = ?,
            ip_address = ?,
            rtsp_port = ?,
            rtsp_path = ?,
            username = ?,
            password = ?

        WHERE id = ?
        """,
        (
            name,
            ip_address,
            rtsp_port,
            rtsp_path,
            username,
            password,
            camera_id
        )
    )


    connection.commit()
    connection.close()


    flash(
        "Cámara actualizada correctamente."
    )


    return redirect(
        url_for("cameras")
    )    


@app.route("/cameras/<int:camera_id>/toggle", methods=["POST"])
@login_required
@admin_required
def toggle_camera(camera_id):

    camera = get_camera_by_id(camera_id)
    if camera is None:
        flash("Cámara no encontrada.")

        return redirect(url_for("cameras"))

    connection = (get_db_connection())


    if camera["active"]:

        try:

            delete_camera_path(
                camera["path_name"]
            )

        except Exception as error:

            print(
                "Advertencia:",
                error
            )


        connection.execute(
            """
            UPDATE cameras
            SET active = 0
            WHERE id = ?
            """,
            (camera_id,)
        )


        message = (
            "Cámara deshabilitada."
        )


    else:

        try:

            add_camera_path(
                camera
            )

        except Exception as error:

            connection.close()

            flash(
                "No fue posible habilitar "
                f"la cámara: {error}"
            )

            return redirect(
                url_for("cameras")
            )


        connection.execute(
            """
            UPDATE cameras
            SET active = 1
            WHERE id = ?
            """,
            (camera_id,)
        )


        message = (
            "Cámara habilitada."
        )


    connection.commit()
    connection.close()


    flash(message)

    return redirect(url_for("cameras"))


@app.route(
    "/cameras/<int:camera_id>/test",
    methods=["POST"]
)
@login_required
@admin_required
def test_camera(camera_id):

    camera = get_camera_by_id(camera_id)

    if camera is None:
        flash("Cámara no encontrada.")
        return redirect(url_for("cameras"))

    success, message = (
        test_camera_connection(dict(camera))
    )

    if success:
        flash("Prueba correcta: " + message)

    else:
        flash("Prueba fallida: " + message)

    return redirect(url_for("cameras"))

@app.route("/cameras/<int:camera_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_camera(camera_id):

    camera = get_camera_by_id(camera_id)

    if camera is None:
        flash("Cámara no encontrada.")
        return redirect(url_for("cameras"))

    try:
        delete_camera_path(camera["path_name"])

    except Exception as error:

        print(
            "Advertencia eliminando "
            "path MediaMTX:",
            error
        )


    connection = get_db_connection()

    connection.execute(
        """
        DELETE FROM cameras
        WHERE id = ?
        """,
        (camera_id,)
    )

    connection.commit()
    connection.close()


    flash(
        "Cámara eliminada correctamente."
    )

    return redirect(
        url_for("cameras")
    )

# =========================================================
# LOGOUT
# =========================================================

@app.route("/logout")
@login_required
def logout():

    logout_user()

    return redirect(url_for("login"))

def normalize_rtsp_path(
    rtsp_path
):

    rtsp_path = (
        rtsp_path.strip()
    )

    if not rtsp_path.startswith(
        "/"
    ):

        rtsp_path = (
            "/"
            + rtsp_path
        )

    return rtsp_path


def camera_duplicate_exists(
    ip_address,
    rtsp_port,
    rtsp_path,
    exclude_id=None
):

    connection = (
        get_db_connection()
    )


    if exclude_id is None:

        camera = connection.execute(
            """
            SELECT id
            FROM cameras
            WHERE ip_address = ?
              AND rtsp_port = ?
              AND rtsp_path = ?
            """,
            (
                ip_address,
                rtsp_port,
                rtsp_path
            )
        ).fetchone()

    else:

        camera = connection.execute(
            """
            SELECT id
            FROM cameras
            WHERE ip_address = ?
              AND rtsp_port = ?
              AND rtsp_path = ?
              AND id != ?
            """,
            (
                ip_address,
                rtsp_port,
                rtsp_path,
                exclude_id
            )
        ).fetchone()


    connection.close()

    return (
        camera is not None
    )

@app.route("/alerts")
@login_required
def alerts():

    alert_rows = (
        get_alerts()
    )


    alert_list = []


    for alert in alert_rows:

        item = dict(
            alert
        )

        item[
            "display_detected_at"
        ] = (
            format_datetime_peru(
                alert[
                    "detected_at"
                ]
            )
        )

        alert_list.append(
            item
        )


    return render_template(
        "alerts.html",
        alerts=alert_list
    )


@app.route(
    "/alerts/<int:alert_id>/delete",
    methods=["POST"]
)
@login_required
@admin_required
def delete_alert(
    alert_id
):

    connection = (
        get_db_connection()
    )


    alert = connection.execute(
        """
        SELECT *
        FROM alerts
        WHERE id = ?
        """,
        (
            alert_id,
        )
    ).fetchone()


    if alert is None:

        connection.close()

        flash(
            "La alerta no existe."
        )

        return redirect(
            url_for(
                "alerts"
            )
        )


    snapshot_path = (
        alert[
            "snapshot_path"
        ]
    )


    # ==========================================
    # ELIMINAR SNAPSHOT
    # ==========================================

    if snapshot_path:

        full_snapshot_path = (
            Path(app.root_path)
            / "evidence"
            / "alerts"
            / snapshot_path
        )


        try:

            if (
                full_snapshot_path.exists()
            ):

                full_snapshot_path.unlink()

        except Exception as error:

            print(
                "Advertencia eliminando "
                "evidencia:",
                error
            )


    # ==========================================
    # ELIMINAR REGISTRO
    # ==========================================

    connection.execute(
        """
        DELETE FROM alerts
        WHERE id = ?
        """,
        (
            alert_id,
        )
    )


    connection.commit()

    connection.close()


    flash(
        "Alerta eliminada correctamente."
    )


    return redirect(
        url_for(
            "alerts"
        )
    )

@app.route(
    "/alerts/<int:alert_id>/recording"
)
@login_required
def alert_recording(
    alert_id
):

    connection = (
        get_db_connection()
    )


    alert = connection.execute(
        """
        SELECT
            alerts.*,
            cameras.name
                AS camera_name
        FROM alerts
        JOIN cameras
          ON cameras.id =
             alerts.camera_id
        WHERE alerts.id = ?
        """,
        (
            alert_id,
        )
    ).fetchone()


    connection.close()


    if alert is None:

        return (
            "Alerta no encontrada",
            404
        )


    #FECHA DE LA ALERTA

    detected_at = (
        datetime.fromisoformat(
            alert[
                "detected_at"
            ].replace(
                "Z",
                "+00:00"
            )
        )
    )

    detected_at_local = (
        detected_at.astimezone(
            PERU_TZ
        )
    )


    display_detected_at = (
        detected_at_local.strftime(
            "%d/%m/%Y %H:%M:%S"
        )
    )


    if (
        detected_at.tzinfo
        is None
    ):

        detected_at = (
            detected_at.replace(
                tzinfo=timezone.utc
            )
        )


    
    #VENTANA DEL INCIDENTE

    start_time = (
        detected_at
        - timedelta(
            seconds=10
        )
    )


    duration = 30

    end_time = (
        start_time
        + timedelta(
            seconds=duration
        )
    )


    display_start_time = (
        start_time
        .astimezone(
            PERU_TZ
        )
        .strftime(
            "%d/%m/%Y %H:%M:%S"
        )
    )


    display_end_time = (
        end_time
        .astimezone(
            PERU_TZ
        )
        .strftime(
            "%d/%m/%Y %H:%M:%S"
        )
    )



    start_rfc3339 = (
        start_time
        .astimezone(
            timezone.utc
        )
        .isoformat()
        .replace(
            "+00:00",
            "Z"
        )
    )


    
    #URL HACIA EL ENDPOINT:
    # /recordings/play

    query = urlencode({
        "camera_id":
            alert[
                "camera_id"
            ],

        "start":
            start_rfc3339,

        "duration":
            duration
    })


    playback_url = (
        f"/recordings/play?"
        f"{query}"
    )


    return render_template(
        "alert_recording.html",

        alert=alert,

        playback_url=
            playback_url,

        display_detected_at=
            display_detected_at,

        display_start_time=
            display_start_time,

        display_end_time=
            display_end_time,

        duration=
            duration
    )

@app.route(
    "/alerts/evidence/<path:filename>"
)
@login_required
def alert_evidence(
    filename
):

    evidence_directory = (
        Path(app.root_path)
        / "evidence"
        / "alerts"
    )


    return send_from_directory(
        str(evidence_directory),
        filename
    )

@app.route(
    "/api/cameras/<int:camera_id>/stream-token"
)
@login_required
def stream_token(camera_id):

    camera = get_camera_by_id(
        camera_id
    )


    if (
        camera is None
        or not camera["active"]
    ):

        return jsonify({
            "error":
                "Cámara no disponible."
        }), 404


    token = (
        stream_token_serializer.dumps({
            "user_id":
                current_user.id,

            "path":
                camera["path_name"]
        })
    )


    return jsonify({
        "token":
            token
    })

@app.route("/mediamtx/auth", methods=["POST"])
def mediamtx_auth():
    data = (
        request.get_json(
            silent=True
        )
        or {}
    )

    action = data.get(
        "action"
    )

    protocol = data.get(
        "protocol"
    )

    path = data.get(
        "path"
    )

    token = data.get(
        "token",
        ""
    )

    client_ip = data.get(
        "ip",
        ""
    )


    #Solo permitimos lectura

    if action != "read":

        return "", 403


    
    #ACCESO RTSP DEL SERVICIO IA

    if protocol == "rtsp":

        expected_token = os.environ.get(
            "ORYGEN_AI_TOKEN"
        )

        if not expected_token:

            print(
                "ORYGEN_AI_TOKEN no configurado."
            )

            return "", 500


        if not token:

            return "", 401


        if not hmac.compare_digest(
            token,
            expected_token
        ):

            return "", 401


        if client_ip not in (
            "127.0.0.1",
            "::1"
        ):

            return "", 403


        camera = (
            get_active_camera_by_path(
                path
            )
        )


        if camera is None:

            return "", 403


        return "", 200


    if protocol == "webrtc":

        if not token:
            return "", 401

        try:
            payload = (stream_token_serializer.loads(token, max_age=120))

        except SignatureExpired:
            return "", 401


        except BadSignature:
            return "", 401


        if (payload.get("path") != path):
            return "", 403


        user = get_user_by_id(payload.get("user_id"))

        if (user is None or not user.is_active):
            return "", 403

        return "", 200

    return "", 403

def roles_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)

            return f(*args, **kwargs)

        return decorated_function

    return decorator

def get_alerts():

    connection = (
        get_db_connection()
    )


    alerts = connection.execute(
        """
        SELECT
            alerts.*,
            cameras.name
                AS camera_name
        FROM alerts
        JOIN cameras
          ON cameras.id =
             alerts.camera_id
        ORDER BY
            alerts.detected_at DESC
        LIMIT 500
        """
    ).fetchall()


    connection.close()

    return alerts

# =========================================================
# RUTA DE PRUEBA PARA PÁGINA 500
# Habilitar temporalmente con ORYGEN_ENABLE_ERROR_TESTS=1
# =========================================================

@app.route("/test/error-500")
@login_required
def test_error_500():

    if os.environ.get("ORYGEN_ENABLE_ERROR_TESTS") != "1":
        abort(404)

    raise RuntimeError("Prueba controlada de error HTTP 500")


# =========================================================
# INICIO
# =========================================================

if __name__ == "__main__":

    try:

        cameras_to_sync = (
            get_active_cameras()
        )

        sync_cameras(
            cameras_to_sync
        )

        print(
            "Cámaras sincronizadas "
            "con MediaMTX."
        )

    except Exception as error:

        print(
            "ADVERTENCIA: no fue posible "
            "sincronizar MediaMTX:"
        )

        print(error)


    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
        use_reloader=False
    )
