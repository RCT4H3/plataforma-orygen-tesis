import time


class PersonAlertGate:

    def __init__(
        self,
        confirm_seconds=0.8,
        max_gap_seconds=0.5,
        min_confidence=0.55,
        min_area_ratio=0.006,
        min_aspect_ratio=0.60,
        max_aspect_ratio=5.5
    ):
        self.confirm_seconds = (
            confirm_seconds
        )

        self.max_gap_seconds = (
            max_gap_seconds
        )

        self.min_confidence = (
            min_confidence
        )

        self.min_area_ratio = (
            min_area_ratio
        )

        self.min_aspect_ratio = (
            min_aspect_ratio
        )

        self.max_aspect_ratio = (
            max_aspect_ratio
        )

        self.states = {}


    def _get_bbox(
        self,
        person
    ):
        if "person_bbox" in person:
            return person["person_bbox"]

        if "bbox" in person:
            return person["bbox"]

        nested = person.get(
            "person"
        )

        if (
            isinstance(
                nested,
                dict
            )
            and
            "bbox" in nested
        ):
            return nested["bbox"]

        return None


    def _get_confidence(
        self,
        person
    ):
        for key in (
            "person_confidence",
            "confidence",
            "conf"
        ):
            if key in person:
                return float(
                    person[key]
                )

        nested = person.get(
            "person"
        )

        if isinstance(
            nested,
            dict
        ):
            for key in (
                "confidence",
                "conf"
            ):
                if key in nested:
                    return float(
                        nested[key]
                    )

        return 0.0


    def filter_for_alerts(
        self,
        camera_id,
        persons,
        frame_shape
    ):
        now = time.monotonic()

        frame_height = (
            frame_shape[0]
        )

        frame_width = (
            frame_shape[1]
        )

        frame_area = (
            frame_width
            * frame_height
        )

        valid_persons = []

        active_keys = set()


        for person in persons:

            track_id = person.get(
                "track_id"
            )

            if track_id is None:
                continue


            bbox = self._get_bbox(
                person
            )

            if bbox is None:
                continue


            x1, y1, x2, y2 = bbox

            width = max(
                1.0,
                x2 - x1
            )

            height = max(
                1.0,
                y2 - y1
            )

            box_area = (
                width
                * height
            )

            area_ratio = (
                box_area
                / frame_area
            )

            aspect_ratio = (
                height
                / width
            )

            confidence = (
                self._get_confidence(
                    person
                )
            )


            geometry_ok = (
                area_ratio
                >= self.min_area_ratio
                and
                aspect_ratio
                >= self.min_aspect_ratio
                and
                aspect_ratio
                <= self.max_aspect_ratio
            )


            confidence_ok = (
                confidence
                >= self.min_confidence
            )


            valid_now = (
                geometry_ok
                and
                confidence_ok
            )


            key = (
                camera_id,
                track_id
            )

            active_keys.add(
                key
            )


            state = self.states.get(
                key
            )


            if state is None:

                state = {
                    "last_seen": now,
                    "valid_since": (
                        now
                        if valid_now
                        else None
                    )
                }

                self.states[
                    key
                ] = state

            else:

                gap = (
                    now
                    - state[
                        "last_seen"
                    ]
                )

                if (
                    gap
                    > self.max_gap_seconds
                ):
                    state[
                        "valid_since"
                    ] = (
                        now
                        if valid_now
                        else None
                    )

                elif not valid_now:

                    state[
                        "valid_since"
                    ] = None

                elif (
                    state[
                        "valid_since"
                    ]
                    is None
                ):

                    state[
                        "valid_since"
                    ] = now


                state[
                    "last_seen"
                ] = now


            valid_since = state[
                "valid_since"
            ]


            if (
                valid_now
                and
                valid_since
                is not None
                and
                (
                    now
                    - valid_since
                )
                >= self.confirm_seconds
            ):

                valid_persons.append(
                    person
                )


        #Limpiar estados viejos
        stale_keys = []

        for key, state in (
            self.states.items()
        ):

            if (
                now
                - state["last_seen"]
                > 5.0
            ):
                stale_keys.append(
                    key
                )


        for key in stale_keys:

            self.states.pop(
                key,
                None
            )


        return valid_persons