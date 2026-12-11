from pathlib import Path

from datetime import (
    datetime,
    timezone
)

import sqlite3
import time

import cv2


BASE_DIR = (
    Path(__file__)
    .resolve()
    .parent
    .parent
)

DATABASE = (
    BASE_DIR
    / "database"
    / "orygen.db"
)

EVIDENCE_DIR = (
    BASE_DIR
    / "evidence"
    / "alerts"
)


class AlertManager:

    def __init__(
        self,
        confirmation_seconds=2.0,
        cooldown_seconds=30.0,
        allowed_gap_seconds=0.6
    ):

        self.confirmation_seconds = (
            confirmation_seconds
        )

        self.cooldown_seconds = (
            cooldown_seconds
        )

        self.allowed_gap_seconds = (
            allowed_gap_seconds
        )

        self.states = {}

        self.last_alerts = {}


        EVIDENCE_DIR.mkdir(
            parents=True,
            exist_ok=True
        )


    def _save_snapshot(
        self,
        camera_id,
        track_id,
        event_type,
        frame
    ):

        now = datetime.now(
            timezone.utc
        )


        filename = (
            f"camera_{camera_id}_"
            f"track_{track_id}_"
            f"{event_type}_"
            f"{now.strftime('%Y%m%d_%H%M%S_%f')}"
            f".jpg"
        )


        camera_directory = (
            EVIDENCE_DIR
            / str(camera_id)
        )


        camera_directory.mkdir(
            parents=True,
            exist_ok=True
        )


        snapshot_path = (
            camera_directory
            / filename
        )


        cv2.imwrite(
            str(snapshot_path),
            frame
        )


        relative_path = (
            snapshot_path
            .relative_to(
                EVIDENCE_DIR
            )
        )


        return (
            str(relative_path)
            .replace(
                "\\",
                "/"
            )
        )


    def _insert_alert(
        self,
        camera_id,
        track_id,
        event_type,
        confidence,
        snapshot_path
    ):

        detected_at = (
            datetime.now(
                timezone.utc
            )
            .isoformat()
        )


        connection = sqlite3.connect(
            DATABASE,
            timeout=10
        )


        connection.execute(
            """
            INSERT INTO alerts (
                camera_id,
                track_id,
                event_type,
                confidence,
                detected_at,
                snapshot_path
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                camera_id,
                track_id,
                event_type,
                confidence,
                detected_at,
                snapshot_path
            )
        )


        connection.commit()

        connection.close()


        print(
            "ALERTA:",
            event_type,
            "| cámara:",
            camera_id,
            "| track:",
            track_id
        )


    def _process_event(
        self,
        camera_id,
        person,
        event_type,
        active,
        confidence,
        frame,
        now
    ):

        track_id = (
            person[
                "track_id"
            ]
        )


        key = (
            camera_id,
            track_id,
            event_type
        )


        # EVENTO NO ACTIVO

        if not active:

            self.states.pop(
                key,
                None
            )

            return


        state = self.states.get(
            key
        )


        # PRIMERA OBSERVACIÓN

        if state is None:

            self.states[
                key
            ] = {

                "first_seen":
                    now,

                "last_seen":
                    now,

                "triggered":
                    False
            }

            return


        # HUBO UNA INTERRUPCIÓN

        if (
            now
            - state["last_seen"]
            > self.allowed_gap_seconds
        ):

            state[
                "first_seen"
            ] = now

            state[
                "triggered"
            ] = False


        state[
            "last_seen"
        ] = now


        duration = (
            now
            - state[
                "first_seen"
            ]
        )


        if (
            duration
            < self.confirmation_seconds
        ):

            return


        if state[
            "triggered"
        ]:

            return
        
        #COOLDOWN

        last_alert = (
            self.last_alerts.get(
                key
            )
        )


        if (
            last_alert is not None
            and
            now - last_alert
            < self.cooldown_seconds
        ):

            state[
                "triggered"
            ] = True

            return


        #GENERAR ALERTA

        snapshot_path = (
            self._save_snapshot(
                camera_id,
                track_id,
                event_type,
                frame
            )
        )


        self._insert_alert(
            camera_id,
            track_id,
            event_type,
            confidence,
            snapshot_path
        )


        self.last_alerts[
            key
        ] = now


        state[
            "triggered"
        ] = True


    def process(
        self,
        camera_id,
        persons,
        frame
    ):

        now = time.monotonic()


        active_keys = set()


        for person in persons:

            track_id = (
                person[
                    "track_id"
                ]
            )

            
            #SIN CASCO

            no_helmet = (
                person[
                    "helmet_status"
                ]
                == "missing"
            )


            helmet_key = (
                camera_id,
                track_id,
                "NO_HELMET"
            )


            active_keys.add(
                helmet_key
            )


            self._process_event(
                camera_id,
                person,
                "NO_HELMET",
                no_helmet,
                person.get(
                    "helmet_confidence"
                ),
                frame,
                now
            )

            # SIN CHALECO
            
            no_vest = (
                person[
                    "vest_status"
                ]
                == "missing"
            )


            vest_key = (
                camera_id,
                track_id,
                "NO_VEST"
            )


            active_keys.add(
                vest_key
            )


            self._process_event(
                camera_id,
                person,
                "NO_VEST",
                no_vest,
                person.get(
                    "vest_confidence"
                ),
                frame,
                now
            )


        #Limpiar estados antiguos de tracks
        #que ya desaparecieron.

        stale_keys = []


        for key, state in (
            self.states.items()
        ):

            if (
                key not in active_keys
                and
                now - state["last_seen"]
                > 3.0
            ):

                stale_keys.append(
                    key
                )


        for key in stale_keys:

            self.states.pop(
                key,
                None
            )