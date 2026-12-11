import math
import time


def calculate_iou(box_a, box_b):
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b

    inter_x1 = max(ax1, bx1)
    inter_y1 = max(ay1, by1)
    inter_x2 = min(ax2, bx2)
    inter_y2 = min(ay2, by2)

    inter_w = max(
        0,
        inter_x2 - inter_x1
    )

    inter_h = max(
        0,
        inter_y2 - inter_y1
    )

    inter_area = (
        inter_w
        * inter_h
    )

    area_a = (
        max(0, ax2 - ax1)
        * max(0, ay2 - ay1)
    )

    area_b = (
        max(0, bx2 - bx1)
        * max(0, by2 - by1)
    )

    union = (
        area_a
        + area_b
        - inter_area
    )

    if union <= 0:
        return 0.0

    return (
        inter_area
        / union
    )


def get_center(box):
    x1, y1, x2, y2 = box

    return (
        (x1 + x2) / 2.0,
        (y1 + y2) / 2.0
    )


def get_diagonal(box):
    x1, y1, x2, y2 = box

    width = max(
        1.0,
        x2 - x1
    )

    height = max(
        1.0,
        y2 - y1
    )

    return math.sqrt(
        width ** 2
        + height ** 2
    )


def center_distance(
    box_a,
    box_b
):
    ax, ay = get_center(
        box_a
    )

    bx, by = get_center(
        box_b
    )

    return math.sqrt(
        (ax - bx) ** 2
        + (ay - by) ** 2
    )


def get_person_bbox(person):

    if "person_bbox" in person:
        return person["person_bbox"]

    if "bbox" in person:
        return person["bbox"]

    nested_person = person.get(
        "person"
    )

    if (
        isinstance(
            nested_person,
            dict
        )
        and
        "bbox"
        in nested_person
    ):
        return nested_person[
            "bbox"
        ]

    return None


class SimplePersonTracker:
    """
    Tracker temporal ligero.

    Combina:
    - IoU
    - distancia entre centros
    - tolerancia ante pérdidas breves
    """

    def __init__(
        self,
        iou_threshold=0.12,
        max_lost_seconds=1.5,
        center_distance_factor=1.5
    ):
        self.iou_threshold = (
            iou_threshold
        )

        self.max_lost_seconds = (
            max_lost_seconds
        )

        self.center_distance_factor = (
            center_distance_factor
        )

        self.tracks = {}

        self.next_track_id = 1


    def _create_track(
        self,
        person,
        now
    ):
        bbox = get_person_bbox(
            person
        )

        if bbox is None:
            return None

        track_id = (
            self.next_track_id
        )

        self.next_track_id += 1

        self.tracks[
            track_id
        ] = {
            "bbox": list(
                bbox
            ),
            "last_seen": now,
            "hits": 1
        }

        return track_id


    def update(
        self,
        persons
    ):
        now = time.monotonic()

        if not persons:
            self._remove_old_tracks(
                now
            )

            return []


        candidates = []


        #POSIBLES ASOCIACIONES

        for (
            track_id,
            track
        ) in self.tracks.items():

            old_box = track[
                "bbox"
            ]

            for (
                person_index,
                person
            ) in enumerate(persons):

                new_box = (
                    get_person_bbox(
                        person
                    )
                )

                if new_box is None:
                    continue


                iou = calculate_iou(
                    old_box,
                    new_box
                )

                distance = (
                    center_distance(
                        old_box,
                        new_box
                    )
                )

                max_distance = max(
                    60.0,
                    self.center_distance_factor
                    * max(
                        get_diagonal(
                            old_box
                        ),
                        get_diagonal(
                            new_box
                        )
                    )
                )


                if (
                    iou
                    >= self.iou_threshold
                    or
                    distance
                    <= max_distance
                ):

                    distance_score = max(
                        0.0,
                        1.0
                        - (
                            distance
                            / max_distance
                        )
                    )

                    score = (
                        0.75
                        * iou
                        +
                        0.25
                        * distance_score
                    )

                    candidates.append(
                        (
                            score,
                            track_id,
                            person_index
                        )
                    )


        
        #MEJORES COINCIDENCIAS

        candidates.sort(
            key=lambda item: item[0],
            reverse=True
        )

        assigned_tracks = set()
        assigned_persons = set()

        person_track_ids = {}


        for (
            score,
            track_id,
            person_index
        ) in candidates:

            if (
                track_id
                in assigned_tracks
            ):
                continue

            if (
                person_index
                in assigned_persons
            ):
                continue


            assigned_tracks.add(
                track_id
            )

            assigned_persons.add(
                person_index
            )

            person_track_ids[
                person_index
            ] = track_id


            person = persons[
                person_index
            ]

            new_bbox = (
                get_person_bbox(
                    person
                )
            )

            if (
                new_bbox
                is not None
            ):

                self.tracks[
                    track_id
                ]["bbox"] = list(
                    new_bbox
                )


            self.tracks[
                track_id
            ]["last_seen"] = now

            self.tracks[
                track_id
            ]["hits"] += 1


        #CREAR TRACKS NUEVOS

        for (
            person_index,
            person
        ) in enumerate(persons):

            if (
                person_index
                in assigned_persons
            ):
                continue


            track_id = (
                self._create_track(
                    person,
                    now
                )
            )


            if (
                track_id
                is not None
            ):

                person_track_ids[
                    person_index
                ] = track_id


        #RESULTADO

        result = []


        for (
            person_index,
            person
        ) in enumerate(persons):

            if (
                person_index
                not in person_track_ids
            ):
                continue


            person_copy = dict(
                person
            )

            person_copy[
                "track_id"
            ] = person_track_ids[
                person_index
            ]

            result.append(
                person_copy
            )


        self._remove_old_tracks(
            now
        )

        return result


    def _remove_old_tracks(
        self,
        now
    ):
        expired = []


        for (
            track_id,
            track
        ) in self.tracks.items():

            if (
                now
                - track[
                    "last_seen"
                ]
                > self.max_lost_seconds
            ):
                expired.append(
                    track_id
                )


        for track_id in expired:

            self.tracks.pop(
                track_id,
                None
            )