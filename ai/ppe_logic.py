def get_box_center(bbox):

    x1, y1, x2, y2 = bbox

    center_x = (
        x1 + x2
    ) / 2

    center_y = (
        y1 + y2
    ) / 2

    return (
        center_x,
        center_y
    )


def point_inside_box(
    point,
    bbox
):

    x, y = point

    x1, y1, x2, y2 = bbox

    return (
        x1 <= x <= x2
        and
        y1 <= y <= y2
    )


def get_head_region(
    person_bbox
):

    x1, y1, x2, y2 = (
        person_bbox
    )

    height = (
        y2 - y1
    )


    return [
        x1,
        y1,
        x2,
        y1 + int(
            height * 0.35
        )
    ]


def get_torso_region(
    person_bbox
):

    x1, y1, x2, y2 = (
        person_bbox
    )

    height = (
        y2 - y1
    )


    return [
        x1,
        y1 + int(
            height * 0.15
        ),
        x2,
        y1 + int(
            height * 0.75
        )
    ]


def choose_best_detection(
    detections
):

    if not detections:
        return None


    return max(
        detections,
        key=lambda detection:
            detection["confidence"]
    )


def associate_ppe_to_persons(
    detections
):

    persons = [
        detection
        for detection in detections
        if detection["class_name"]
        == "Person"
    ]


    helmets = [
        detection
        for detection in detections
        if detection["class_name"]
        in (
            "helmet",
            "no_helmet"
        )
    ]


    vests = [
        detection
        for detection in detections
        if detection["class_name"]
        in (
            "vest",
            "no_vest"
        )
    ]


    results = []


    for index, person in enumerate(
        persons,
        start=1
    ):

        person_bbox = (
            person["bbox"]
        )


        head_region = (
            get_head_region(
                person_bbox
            )
        )


        torso_region = (
            get_torso_region(
                person_bbox
            )
        )


        
        #CASCO
        

        helmet_candidates = []


        for helmet in helmets:

            center = get_box_center(
                helmet["bbox"]
            )


            if point_inside_box(
                center,
                head_region
            ):

                helmet_candidates.append(
                    helmet
                )


        helmet_detection = (
            choose_best_detection(
                helmet_candidates
            )
        )


      
        #CHALECO
       

        vest_candidates = []


        for vest in vests:

            center = get_box_center(
                vest["bbox"]
            )


            if point_inside_box(
                center,
                torso_region
            ):

                vest_candidates.append(
                    vest
                )


        vest_detection = (
            choose_best_detection(
                vest_candidates
            )
        )


  
        #ESTADO CASCO
     

        if helmet_detection is None:

            helmet_status = (
                "unknown"
            )

            helmet_confidence = (
                None
            )

        elif (
            helmet_detection[
                "class_name"
            ]
            == "helmet"
        ):

            helmet_status = (
                "ok"
            )

            helmet_confidence = (
                helmet_detection[
                    "confidence"
                ]
            )

        else:

            helmet_status = (
                "missing"
            )

            helmet_confidence = (
                helmet_detection[
                    "confidence"
                ]
            )


     
        #ESTADO CHALECO
  

        if vest_detection is None:

            vest_status = (
                "unknown"
            )

            vest_confidence = (
                None
            )

        elif (
            vest_detection[
                "class_name"
            ]
            == "vest"
        ):

            vest_status = (
                "ok"
            )

            vest_confidence = (
                vest_detection[
                    "confidence"
                ]
            )

        else:

            vest_status = (
                "missing"
            )

            vest_confidence = (
                vest_detection[
                    "confidence"
                ]
            )


        #ESTADO GENERAL
        

        if (
            helmet_status
            == "missing"
            or
            vest_status
            == "missing"
        ):

            compliance_status = (
                "violation"
            )

        elif (
            helmet_status
            == "ok"
            and
            vest_status
            == "ok"
        ):

            compliance_status = (
                "compliant"
            )

        else:

            compliance_status = (
                "unknown"
            )


        results.append({

            "person_id":
                index,

            "person_bbox":
                person_bbox,

            "person_confidence":
                person[
                    "confidence"
                ],

            "helmet_status":
                helmet_status,

            "helmet_confidence":
                helmet_confidence,

            "vest_status":
                vest_status,

            "vest_confidence":
                vest_confidence,

            "compliance_status":
                compliance_status
        })


    return results