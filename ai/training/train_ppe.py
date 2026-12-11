from pathlib import Path

import torch
from ultralytics import YOLO


BASE_DIR = Path(__file__).resolve().parents[2]

RUNS_DIR = BASE_DIR / "ai" / "runs"

DATASET_YAML = (
    BASE_DIR
    / "ai"
    / "training"
    / "construction-ppe-local.yaml"
)


def main():

    print("====================================")
    print(" ORYGEN - Entrenamiento EPP")
    print("====================================")

    print(
        "Python:",
        __import__("sys").version
    )

    print(
        "CUDA disponible:",
        torch.cuda.is_available()
    )

    if not torch.cuda.is_available():

        raise RuntimeError(
            "CUDA no está disponible."
        )


    print(
        "GPU:",
        torch.cuda.get_device_name(0)
    )


    print(
        "\nCargando YOLOv8n..."
    )

    model = YOLO(
        "yolov8n.pt"
    )


    print(
        "\nIniciando entrenamiento final EPP..."
    )


    model.train(
        data=str(DATASET_YAML),

        epochs=50,

        imgsz=640,

        batch=8,

        device=0,

        workers=0,

        amp=True,

        cache=False,

        deterministic=False,

        patience=15,

        project=str(RUNS_DIR),

        name="yolov8n_ppe_final",

        plots=False
    )


    print(
        "\nEntrenamiento final terminado."
    )


if __name__ == "__main__":
    main()