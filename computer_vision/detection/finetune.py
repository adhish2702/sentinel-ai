"""Fine-tune YOLO on your own football frames and register the result as ``football_detector``.

    python -m computer_vision.detection.finetune path/to/dataset --epochs 50 --base yolo11s.pt

The dataset uses the usual YOLO layout with a ``data.yaml``::

    dataset/
      data.yaml            names: {0: player, 1: goalkeeper, 2: referee, 3: ball}
      images/train/*.jpg   images/val/*.jpg
      labels/train/*.txt   labels/val/*.txt      one line per box: class x_centre y_centre width height (0-1)

SENTINEL AI ships no football weights: the repository contains no labelled frames. Until this has been run
on a real dataset, the pipeline uses the general COCO detector.
"""

from __future__ import annotations

import argparse
import logging
import math
import shutil
from pathlib import Path

import yaml

from computer_vision.detection.detector import (
    KIND_BY_NAME,
    REGISTRY_NAME,
    load_ultralytics,
    pretrained_weights,
    resolve_device,
)
from shared.config import get_settings
from shared.registry import artifact_dir, new_version, register
from shared.tracking import tracked_run

log = logging.getLogger("sentinel.cv.finetune")

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
MAX_REPORTED = 12


def _class_names(raw) -> dict[int, str]:
    names = dict(enumerate(raw)) if isinstance(raw, list) else raw
    if not isinstance(names, dict) or not names:
        raise ValueError("data.yaml needs 'names', a list or a mapping of class numbers to names.")
    names = {int(k): str(v).strip().lower() for k, v in names.items()}
    unknown = sorted(set(names.values()) - set(KIND_BY_NAME))
    if unknown:
        raise ValueError(f"Unknown class names {unknown}. Use player, goalkeeper, referee and ball.")
    if "player" not in names.values() and "person" not in names.values():
        raise ValueError("The dataset needs a 'player' class.")
    if sorted(names) != list(range(len(names))):
        raise ValueError("Class numbers must run from 0 without gaps.")
    return names


def _check_label(path: Path, classes: int, problems: list[str]) -> list[int]:
    found = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split()
        try:
            kind, *box = int(float(parts[0])), *(float(v) for v in parts[1:])
        except ValueError:
            problems.append(f"{path.name} line {number}: not a number")
            continue
        if len(box) != 4:
            problems.append(f"{path.name} line {number}: expected 5 values, found {len(parts)}")
        elif not 0 <= kind < classes:
            problems.append(f"{path.name} line {number}: class {kind} is not in data.yaml")
        elif not all(math.isfinite(v) and 0 <= v <= 1 for v in box) or box[2] <= 0 or box[3] <= 0:
            problems.append(f"{path.name} line {number}: box values must lie between 0 and 1")
        else:
            found.append(kind)
    return found


def validate_dataset(root: Path) -> dict:
    """Check layout and every label file. Returns counts, raises ``ValueError`` listing the problems found."""
    root = Path(root).resolve()
    config = root / "data.yaml"
    if not config.is_file():
        raise ValueError(f"No data.yaml in {root}.")
    try:
        data = yaml.safe_load(config.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ValueError(f"data.yaml is not valid YAML: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("data.yaml must contain a mapping.")
    names = _class_names(data.get("names"))
    problems: list[str] = []
    summary: dict = {"root": str(root), "names": names, "splits": {}}
    for split in ("train", "val"):
        folder = (root / str(data.get(split) or f"images/{split}")).resolve()
        if not folder.is_relative_to(root):
            raise ValueError(f"The '{split}' folder must be inside the dataset folder.")
        images = sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES) if folder.is_dir() else []
        if not images:
            raise ValueError(f"No images found for '{split}' in {folder}.")
        boxes, unlabelled = dict.fromkeys(names.values(), 0), 0
        for image in images:
            relative = image.relative_to(root).parts
            if "images" not in relative:
                raise ValueError("Image folders must be called 'images' and label folders 'labels'.")
            at = len(relative) - 1 - relative[::-1].index("images")
            label = root.joinpath(*relative[:at], "labels", *relative[at + 1:]).with_suffix(".txt")
            if not label.is_file():
                unlabelled += 1  # allowed: a background picture without boxes
                continue
            for kind in _check_label(label, len(names), problems):
                boxes[names[kind]] += 1
        if not sum(boxes.values()):
            problems.append(f"'{split}' has no boxes at all")
        summary["splits"][split] = {"folder": str(folder), "images": len(images), "without_labels": unlabelled, "boxes": boxes}
    if problems:
        more = f" ... and {len(problems) - MAX_REPORTED} more" if len(problems) > MAX_REPORTED else ""
        raise ValueError("The dataset has problems: " + "; ".join(problems[:MAX_REPORTED]) + more)
    return summary


def finetune(dataset: Path, *, base_model: str = "yolo11s.pt", epochs: int = 50, image_size: int = 1280, batch: int = 4,
             device: str = "auto", seed: int = 0, activate: bool = True) -> dict:
    """Validate, train, log to MLflow, register. Returns ``{model_id, version, metrics, weights}``."""
    summary = validate_dataset(dataset)
    ultralytics = load_ultralytics()
    version, device = new_version(), resolve_device(device)
    work = get_settings().runtime_dir / "finetune" / version
    work.mkdir(parents=True, exist_ok=True)
    # absolute paths, because Ultralytics resolves relative ones against its own dataset folder
    config = work / "data.yaml"
    config.write_text(yaml.safe_dump({"path": summary["root"], "train": summary["splits"]["train"]["folder"],
                                      "val": summary["splits"]["val"]["folder"], "names": summary["names"]}), encoding="utf-8")
    params = {"base_model": base_model, "epochs": epochs, "image_size": image_size, "batch": batch, "device": device, "seed": seed}
    model = ultralytics.YOLO(str(pretrained_weights(base_model)))
    try:
        with tracked_run("football-detector", model=REGISTRY_NAME, tags={"framework": "ultralytics"}) as run:
            run.params({**params, "splits": summary["splits"]})

            def log_epoch(trainer) -> None:
                values = {**trainer.label_loss_items(trainer.tloss, prefix="train"), **trainer.metrics}
                run.metrics({k.replace("(", "_").replace(")", ""): float(v) for k, v in values.items()}, step=trainer.epoch + 1)

            model.add_callback("on_fit_epoch_end", log_epoch)
            result = model.train(data=str(config), epochs=epochs, imgsz=image_size, batch=batch, device=device, seed=seed,
                                 deterministic=True, workers=0, project=str(work), name="run", exist_ok=True, plots=False,
                                 patience=max(10, epochs // 4), verbose=False)
            metrics = {"map50": float(result.box.map50), "map50_95": float(result.box.map),
                       "precision": float(result.box.mp), "recall": float(result.box.mr)}
            per_class = {summary["names"][int(c)]: round(float(v), 4)
                         for c, v in zip(result.box.ap_class_index, result.box.ap50, strict=True)}
            run.metrics({"final": metrics})
            best = Path(model.trainer.best)
            target = artifact_dir(REGISTRY_NAME, version) / "model.pt"
            shutil.copy2(best if best.exists() else Path(model.trainer.last), target)
            model_id = register(
                name=REGISTRY_NAME, version=version, algorithm=f"YOLO fine-tuned from {base_model}", task="detection",
                metrics={k: round(v, 5) for k, v in metrics.items()}, params=params,
                report={"dataset": summary, "map50_by_class": per_class,
                        "note": "Scores are for the validation images of the supplied dataset only."},
                artifact_name="model.pt", mlflow_run_id=run.run_id, activate=activate)
    finally:
        shutil.rmtree(work, ignore_errors=True)  # checkpoints and caches; the chosen weights are in the registry
    log.info("football_detector %s registered, mAP50 %.3f", version, metrics["map50"])
    return {"model_id": model_id, "version": version, "metrics": metrics, "weights": str(target)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tune the football detector on a YOLO-format dataset.")
    parser.add_argument("dataset", type=Path, help="folder with data.yaml, images/ and labels/")
    parser.add_argument("--base", default="yolo11s.pt")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--image-size", type=int, default=1280)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--check-only", action="store_true", help="validate the dataset and stop")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        if args.check_only:
            for split, info in validate_dataset(args.dataset)["splits"].items():
                log.info("%s: %d images, boxes %s", split, info["images"], info["boxes"])
            return
        finetune(args.dataset, base_model=args.base, epochs=args.epochs, image_size=args.image_size, batch=args.batch,
                 device=args.device)
    except ValueError as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
