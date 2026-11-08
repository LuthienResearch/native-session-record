"""Unprivileged build driver; only Docker calls use the supplied operator command."""

from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import shutil
import subprocess
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--docker", default="docker")
    parser.add_argument("--vendor", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    context = root / ".scratch/experiment-images"
    context.mkdir(parents=True, exist_ok=True)
    binary = args.vendor / "bin/codex"
    version = subprocess.check_output([str(binary), "--version"], text=True).strip()
    if version != "codex-cli 0.155.0":
        raise SystemExit("unexpected Codex version")
    shutil.copytree(args.vendor, context / "codex", dirs_exist_ok=True)
    shutil.copyfile(root / "infra/experiments/bootstrap.py", context / "bootstrap.py")
    shutil.copyfile(root / "infra/experiments/snapshot.py", context / "snapshot.py")
    shutil.copyfile(root / "infra/experiments/native_record.py", context / "native_record.py")
    shutil.copytree(
        root / "src/nsr_study",
        context / "dns-source/nsr_study",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    shutil.copyfile(root / "infra/experiments/relay.py", context / "relay.py")
    docker = shlex.split(args.docker)
    images = {}
    for name in ("subject", "monitor", "dns", "relay"):
        recipe = root / f"infra/experiments/{name}.Dockerfile"
        shutil.copyfile(recipe, context / "Dockerfile")
        tag = f"nsr-{name}:baseline-v1"
        subprocess.run([*docker, "build", "-t", tag, str(context)], check=True)
        image = subprocess.check_output(
            [*docker, "image", "inspect", "--format", "{{.Id}}", tag], text=True
        ).strip()
        images[name] = {
            "image": image,
            "recipe_sha256": hashlib.sha256(recipe.read_bytes()).hexdigest(),
        }
    result = {
        "codex_version": version,
        "codex_binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
        "images": images,
    }
    (context / "pins.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
