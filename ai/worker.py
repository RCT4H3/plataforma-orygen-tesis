import os
import sys
import time
import argparse
import sqlite3
import urllib.parse
import threading
import cv2
from detector import PPEDetector
from ppe_logic import (
    associate_ppe_to_persons
)

from tracker import (
    SimplePersonTracker
)

from person_gate import PersonAlertGate

from alert_manager import (
    AlertManager
)

BASE_DIR = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__),
        ".."
    )
)

DATABASE = os.path.join(
    BASE_DIR,
    "database",
    "orygen.db"
)

MEDIAMTX_HOST = "127.0.0.1"
MEDIAMTX_RTSP_PORT = 8554


def get_camera(camera_id=None):

    connection = sqlite3.connect(
        DATABASE
    )

    connection.row_factory = (
        sqlite3.Row
    )


    if camera_id is None:

        camera = connection.execute(
            """
            SELECT *
            FROM cameras
            WHERE active = 1
            ORDER BY id ASC
            LIMIT 1
            """
        ).fetchone()

    else:

        camera = connection.execute(
            """
            SELECT *
            FROM cameras
            WHERE id = ?
              AND active = 1
            """,
            (camera_id,)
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
            "no está configurada."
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


class LatestFrameReader:

    def __init__(self, rtsp_url):

        self.capture = cv2.VideoCapture(
            rtsp_url,
            cv2.CAP_FFMPEG
        )

        self.capture.set(
            cv2.CAP_PROP_BUFFERSIZE,
            1
        )

        if not self.capture.isOpened():
            raise RuntimeError(
                "No se pudo abrir el stream RTSP."
            )


        self.lock = threading.Lock()

        self.frame = None

        self.running = False

        self.thread = None


    def start(self):

        self.running = True

        self.thread = threading.Thread(
            target=self._reader_loop,
            daemon=True
        )

        self.thread.start()

        return self


    def _reader_loop(self):

        while self.running:

            ok, frame = (
                self.capture.read()
            )


            if not ok:
                continue


            with self.lock:

                # Reemplaza el frame anterior.
                # No acumulamos cola.
                self.frame = frame


    def read(self):

        with self.lock:

            if self.frame is None:
                return None


            return self.frame.copy()


    def stop(self):

        self.running = False


        if self.thread is not None:

            self.thread.join(
                timeout=2
            )


        self.capture.release()


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--camera-id",
        type=int,
        default=None
    )

    args = parser.parse_args()


    camera = get_camera(
        args.camera_id
    )


    if camera is None:

        print(
            "No existe una cámara activa "
            "para procesar."
        )

        sys.exit(1)


    print(
        f"Cámara seleccionada: "
        f"{camera['name']}"
    )

    print(
        f"Path MediaMTX: "
        f"{camera['path_name']}"
    )


    rtsp_url = build_rtsp_url(
        camera
    )


    try:

        reader = LatestFrameReader(
            rtsp_url
        ).start()

    except RuntimeError as error:

        print(error)

        sys.exit(1)


    print(
        "Stream RTSP abierto correctamente."
    )

    print(
        "Presiona Q para cerrar."
    )

    print(
        "Cargando modelo YOLO..."
    )

    detector = PPEDetector(
        confidence=0.40
    )

    tracker = SimplePersonTracker(
        iou_threshold=0.12,
        max_lost_seconds=1.5,
        center_distance_factor=1.5
    )

    person_gate = PersonAlertGate(
        confirm_seconds=0.8,
        min_confidence=0.55,
        min_area_ratio=0.006,
        min_aspect_ratio=0.20
    )


    alert_manager = AlertManager(
        confirmation_seconds=2.0,
        cooldown_seconds=30.0
    )

    print(
        "Modelo YOLO cargado."
    )


    frame_count = 0

    start_time = time.time()

    current_fps = 0.0

    print(
        "Esperando primer frame..."
    )

    while reader.read() is None:

        time.sleep(0.01)


    print(
        "Primer frame recibido."
    )


    while True:

        frame = reader.read()


        if frame is None:

            time.sleep(0.005)

            continue

        #INFERENCIA EPP

        inference_start = (
            time.perf_counter()
        )


        detections = detector.detect(
            frame
        )


        inference_end = (
            time.perf_counter()
        )
        


        inference_ms = (
            inference_end
            - inference_start
        ) * 1000

        persons_ppe = (
            associate_ppe_to_persons(
                detections
            )
        )

        print(
            "DEBUG PPE | persons_ppe:",
            len(persons_ppe),
            "| contenido:",
            persons_ppe
        )

        tracked_persons = (
            tracker.update(
                persons_ppe
            )
        )

        alert_persons = (
            person_gate.filter_for_alerts(
                camera_id=camera["id"],
                persons=tracked_persons,
                frame_shape=frame.shape
            )
        )

        if detections or tracked_persons or alert_persons:
            print(
                "DEBUG ALERTAS | detecciones:",
                [
                    (
                        d.get("class_name"),
                        round(float(d.get("confidence", 0)), 2)
                    )
                    for d in detections
                ],
                "| tracked:",
                len(tracked_persons),
                "| gate:",
                len(alert_persons)
            )

            for person in tracked_persons:
                print(
                    "  TRACK",
                    person.get("track_id"),
                    "| conf:",
                    person.get("person_confidence"),
                    "| helmet:",
                    person.get("helmet_status"),
                    "| helmet_conf:",
                    person.get("helmet_confidence"),
                    "| vest:",
                    person.get("vest_status"),
                    "| vest_conf:",
                    person.get("vest_confidence")
                )

        #DIBUJAR DETECCIONES

        for detection in detections:

            x1, y1, x2, y2 = (
                detection["bbox"]
            )

            confidence = (
                detection["confidence"]
            )

            class_name = (
                detection["class_name"]
            )


            cv2.rectangle(
                frame,
                (x1, y1),
                (x2, y2),
                (0, 255, 0),
                2
            )


            label = (
                f"{class_name} "
                f"{confidence:.2f}"
            )


            cv2.putText(
                frame,
                label,
                (
                    x1,
                    max(
                        y1 - 10,
                        20
                    )
                ),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2,
                cv2.LINE_AA
            )

        

        for person in tracked_persons:

            x1, y1, x2, y2 = (
                person["person_bbox"]
            )


            helmet_status = (
                person["helmet_status"]
            )

            vest_status = (
                person["vest_status"]
            )

            compliance_status = (
                person[
                    "compliance_status"
                ]
            )


            #TEXTO CASCO

            if helmet_status == "ok":

                helmet_text = (
                    "Casco: SI"
                )

            elif helmet_status == "missing":

                helmet_text = (
                    "Casco: NO"
                )

            else:

                helmet_text = (
                    "Casco: ?"
                )


            #TEXTO CHALECO

            if vest_status == "ok":

                vest_text = (
                    "Chaleco: SI"
                )

            elif vest_status == "missing":

                vest_text = (
                    "Chaleco: NO"
                )

            else:

                vest_text = (
                    "Chaleco: ?"
                )


        
            #ESTADO GENERAL

            if (
                compliance_status
                == "compliant"
            ):

                status_text = (
                    "CUMPLE"
                )

                box_color = (
                    0,
                    255,
                    0
                )

            elif (
                compliance_status
                == "violation"
            ):

                status_text = (
                    "INCUMPLIMIENTO"
                )

                box_color = (
                    0,
                    0,
                    255
                )

            else:

                status_text = (
                    "NO DETERMINADO"
                )

                box_color = (
                    0,
                    255,
                    255
                )


            #CAJA DE PERSONA

            cv2.rectangle(
                frame,
                (x1, y1),
                (x2, y2),
                box_color,
                3
            )

            #INFORMACIÓN
        

            person_label = (
                f"Persona "
                f"{person['track_id']} | "
                f"{helmet_text} | "
                f"{vest_text} | "
                f"{status_text}"
            )


            cv2.putText(
                frame,
                person_label,
                (
                    x1,
                    max(
                        y1 - 15,
                        25
                    )
                ),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                box_color,
                2,
                cv2.LINE_AA
            )

        alert_manager.process(
            camera_id=camera["id"],
            persons=alert_persons,
            frame=frame
        )

        #CONTADORES EPP

        person_count = sum(
            1
            for detection in detections
            if detection["class_name"]
            == "Person"
        )


        helmet_count = sum(
            1
            for detection in detections
            if detection["class_name"]
            == "helmet"
        )


        no_helmet_count = sum(
            1
            for detection in detections
            if detection["class_name"]
            == "no_helmet"
        )


        vest_count = sum(
            1
            for detection in detections
            if detection["class_name"]
            == "vest"
        )


        no_vest_count = sum(
            1
            for detection in detections
            if detection["class_name"]
            == "no_vest"
        )

        #FPS

        frame_count += 1


        elapsed = (
            time.time()
            - start_time
        )


        if elapsed >= 1:

            current_fps = (
                frame_count
                / elapsed
            )

            frame_count = 0

            start_time = time.time()

        # INFORMACIÓN

        cv2.putText(
            frame,
            (
                f"{camera['name']} "
                f"| FPS: {current_fps:.1f}"
            ),
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
            cv2.LINE_AA
        )


        cv2.putText(
            frame,
            (
                f"Personas: {person_count} | "
                f"Casco: {helmet_count} | "
                f"Sin casco: {no_helmet_count}"
            ),
            (20, 75),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
            cv2.LINE_AA
        )


        cv2.putText(
            frame,
            (
                f"Chaleco: {vest_count} | "
                f"Sin chaleco: {no_vest_count}"
            ),
            (20, 105),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
            cv2.LINE_AA
        )


        cv2.putText(
            frame,
            (
                f"Inferencia: "
                f"{inference_ms:.1f} ms"
            ),
            (20, 135),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
            cv2.LINE_AA
        )

        #MOSTRAR VIDEO

        cv2.imshow(
            "ORYGEN - Deteccion EPP",
            frame
        )


        key = (
            cv2.waitKey(1)
            & 0xFF
        )


        if key == ord("q"):

            break


    reader.stop()

    cv2.destroyAllWindows()


    print(
        "Worker finalizado."
    )


if __name__ == "__main__":
    main()