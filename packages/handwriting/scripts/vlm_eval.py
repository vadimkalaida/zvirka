"""Dev experiment: local vision-language model (llama.cpp) on handwriting photos.

    uv run python scripts/vlm_eval.py IMAGE [IMAGE ...] --model M.gguf --mmproj P.gguf [--cpu4]

For each IMAGE, if IMAGE with .txt suffix exists it is used as ground truth for a CER score.
Runs llama-mtmd-cli with ALL network access denied by macOS sandbox-exec (proves offline use).
--cpu4 limits to 4 CPU threads and no GPU, approximating a 4-core Windows PC.
"""

from __future__ import annotations

import argparse
import subprocess
import tempfile
import time
from pathlib import Path

from rapidfuzz.distance import Levenshtein

PROMPT = (
    "Перепиши весь рукописний текст з цього зображення точно так, як він написаний, "
    "рядок за рядком. Зберігай мову кожного слова (українська, англійська, німецька), "
    "усі цифри та розділові знаки. Не перекладай, не виправляй і нічого не додавай. "
    "Виведи лише сам текст."
)
NO_NET = "(version 1)\n(allow default)\n(deny network*)\n"


def norm(t: str) -> str:
    return "\n".join(" ".join(line.split()) for line in t.strip().splitlines() if line.strip())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--model", required=True)
    ap.add_argument("--mmproj", required=True)
    ap.add_argument("--cpu4", action="store_true")
    args = ap.parse_args()
    with tempfile.NamedTemporaryFile("w", suffix=".sb", delete=False) as sb:
        sb.write(NO_NET)
    for img in args.images:
        cmd = ["sandbox-exec", "-f", sb.name, "llama-mtmd-cli", "-m", args.model,
               "--mmproj", args.mmproj, "--image", img, "-p", PROMPT, "--temp", "0",
               "-n", "600", "--no-warmup"]  # fmt: skip
        if args.cpu4:
            cmd += ["-t", "4", "-ngl", "0", "--no-mmproj-offload"]
        t = time.time()
        out = subprocess.run(cmd, capture_output=True, text=True)
        dt = time.time() - t
        text = out.stdout.strip()
        truth_p = Path(img).with_suffix(".txt")
        score = ""
        if truth_p.exists():
            truth = norm(truth_p.read_text("utf-8"))
            cer = Levenshtein.distance(norm(text), truth) / max(1, len(truth))
            score = f"  CER {cer:.1%}"
        print(f"===== {Path(img).name}  {dt:.0f}s{score}  (exit {out.returncode})")
        print(text if text else out.stderr[-800:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
