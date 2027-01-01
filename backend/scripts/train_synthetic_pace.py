"""Run from backend: python -m scripts.train_synthetic_pace (prints JSON)."""
import json

from app.prediction.training import train


if __name__ == "__main__":
    print(json.dumps(train(), sort_keys=True, indent=2, allow_nan=False))
