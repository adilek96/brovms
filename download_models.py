"""Fetch the five public ONNX models used by broVMS. Run from the project root."""
import hashlib
from pathlib import Path
import tempfile
from urllib.request import urlopen
from shutil import copyfileobj

ROOT = Path(__file__).resolve().parent / "ai"
ZOO = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
MODELS = {
    "yolox_nano.onnx": ("https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx", "C789161ED43C8269FCD4E67C67EEEB4E80C622DA2EB296A20BC6007BD18A0B7D"),
    "yunet.onnx": (ZOO+"face_detection_yunet/face_detection_yunet_2023mar.onnx", "8F2383E4DD3CFBB4553EA8718107FC0423210DC964F9F4280604804ED2552FA4"),
    "sface.onnx": (ZOO+"face_recognition_sface/face_recognition_sface_2021dec.onnx", "0BA9FBFA01B5270C96627C4EF784DA859931E02F04419C829E83484087C34E79"),
    "plate.onnx": ("https://github.com/ankandrew/open-image-models/releases/download/assets/yolo-v9-t-416-license-plates-end2end.onnx", "0469D81F176081671CA4CACA1E05F94758EAE2F9F659BB8A6C410216F2173FE4"),
    "ocr.onnx": ("https://github.com/ankandrew/cnn-ocr-lp/releases/download/arg-plates/cct_xs_v2_global.onnx", "8031AFB5FDC6B4D80462C9D542F1284EBD2CFDDF5DBACD62609848D7E2855F44"),
}


def verify(path, digest):
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest().upper() != digest:
            raise ValueError(f"SHA-256 mismatch: {path.name}. Check the model before continuing.")


def main():
    for name, (url, digest) in MODELS.items():
        target = ROOT / name
        if target.exists():
            verify(target, digest)
        else:
            with tempfile.TemporaryDirectory(dir=ROOT) as folder:
                temp = Path(folder) / name
                with urlopen(url, timeout=90) as response, temp.open("wb") as file:
                    copyfileobj(response, file)
                verify(temp, digest)
                temp.rename(target)
        print(f"Verified {name}")


if __name__ == "__main__":
    main()
