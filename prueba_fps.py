import os
import time
import sqlite3
import urllib.parse
import cv2


BASE_DIR = os.path.abspath(
    os.path.dirname(__file__)
)

DATABASE = os.path.join(
    BASE_DIR,
    "database",
    "orygen.db"
)

MEDIAMTX_HOST = "127.0.0.1"
MEDIAMTX_RTSP_PORT = 8554

DURATION = 60
RUNS = 3


def get_active_camera():

    connection = sqlite3.connect(
        DATABASE
    )

    connection.row_factory = (
        sqlite3.Row
    )

    camera = connection.execute(
        """
        SELECT *
        FROM cameras
        WHERE active = 1
        ORDER BY id ASC
        LIMIT 1
        """
    ).fetchone()

    connection.close()

    return camera


def build_rtsp_url(camera):

    token = os.environ.get(
        "ORYGEN_AI_TOKEN"
    )

    if not token:
        raise RuntimeError(
            "La variable ORYGEN_AI_TOKEN "
            "no está configurada en esta consola."
        )

    safe_path = urllib.parse.quote(
        camera["path_name"],
        safe=""
    )

    safe_token = urllib.parse.quote(
        token,
        safe=""
    )

    return (
        f"rtsp://"
        f"{MEDIAMTX_HOST}:"
        f"{MEDIAMTX_RTSP_PORT}/"
        f"{safe_path}"
        f"?token={safe_token}"
    )


camera = get_active_camera()

if camera is None:
    raise RuntimeError(
        "No existe una cámara activa."
    )

URL = build_rtsp_url(
    camera
)

print(
    "PRUEBA DE CONTINUIDAD Y FPS"
)

print(
    "-" * 60
)

print(
    "Cámara:",
    camera["name"]
)

print(
    "Path:",
    camera["path_name"]
)


for run in range(
    1,
    RUNS + 1
):

    cap = cv2.VideoCapture(
        URL,
        cv2.CAP_FFMPEG
    )

    if not cap.isOpened():
        raise RuntimeError(
            "No se pudo abrir el flujo RTSP"
        )

    nominal_fps = cap.get(
        cv2.CAP_PROP_FPS
    )

    frames = 0
    read_failures = 0

    start = time.perf_counter()

    while (
        time.perf_counter()
        - start
        < DURATION
    ):

        ok, frame = cap.read()

        if ok:
            frames += 1

        else:
            read_failures += 1
            time.sleep(0.005)

    elapsed = (
        time.perf_counter()
        - start
    )

    effective_fps = (
        frames
        / elapsed
    )

    cap.release()

    print()
    print(
        f"Ejecución {run}"
    )

    print(
        f"Duración real: "
        f"{elapsed:.2f} s"
    )

    print(
        f"FPS nominal: "
        f"{nominal_fps:.2f}"
    )

    print(
        f"Cuadros recibidos: "
        f"{frames}"
    )

    print(
        f"FPS efectivo: "
        f"{effective_fps:.2f}"
    )

    print(
        f"Fallos de lectura: "
        f"{read_failures}"
    )

    if run < RUNS:

        print(
            "Pausa de 5 segundos..."
        )

        time.sleep(5)


print()
print(
    "PRUEBA FINALIZADA"
)