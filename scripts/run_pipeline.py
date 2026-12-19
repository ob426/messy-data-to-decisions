"""Run the whole pipeline: python scripts/run_pipeline.py [--regenerate]"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.pipeline import run  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--regenerate", action="store_true",
                    help="rebuild the synthetic source exports from the seed first")
    ap.add_argument("--no-figures", action="store_true")
    ap.add_argument("--no-dashboard", action="store_true")
    args = ap.parse_args()
    run(regenerate=args.regenerate, figures=not args.no_figures, dashboard=not args.no_dashboard)
