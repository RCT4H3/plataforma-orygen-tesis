from pathlib import Path

import torch
from ultralytics import YOLO


BASE_DIR = Path(__file__).resolve().parent

DEFAULT_MODEL = (
    BASE_DIR
    / "models"
    / "orygen_ppe_yolov8n.pt"
)


class PPEDetector:

    def __init__(
        self,
        model_path=DEFAULT_MODEL,
        confidence=0.40
    ):

        self.device = (
            0
            if torch.cuda.is_available()
            else "cpu"
        )

        print(
            "Dispositivo IA:",
            torch.cuda.get_device_name(0)
            if self.device == 0
            else "CPU"
        )

        print(
            "Modelo EPP:",
            model_path
        )

        self.model = YOLO(
            str(model_path)
        )

        self.confidence = confidence


    def detect(
        self,
        frame
    ):

        results = self.model.predict(
            source=frame,
            conf=self.confidence,
            classes=[
                0,   #helmet
                2,   #vest
                5,   #Person
                6,   #no_helmet
                11   #no_vest
            ],
            device=self.device,
            verbose=False
        )

        detections = []


        for result in results:

            if result.boxes is None:
                continue


            for box in result.boxes:

                class_id = int(
                    box.cls[0].item()
                )


                class_name = (
                    self.model.names[
                        class_id
                    ]
                )


                confidence = float(
                    box.conf[0].item()
                )


                x1, y1, x2, y2 = (
                    box.xyxy[0]
                    .cpu()
                    .tolist()
                )


                detections.append({
                    "class_id":
                        class_id,

                    "class_name":
                        class_name,

                    "confidence":
                        confidence,

                    "bbox": [
                        int(x1),
                        int(y1),
                        int(x2),
                        int(y2)
                    ]
                })


        return detections