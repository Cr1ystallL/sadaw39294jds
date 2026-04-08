import json
import os

CONFIG_FILE = "config.json"

def load_config() -> dict:
    if not os.path.exists(CONFIG_FILE):
        return {
            "accounts": [],
            "source_id": "",
            "destination_ids": []
        }
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            # Convert old string accounts to dicts
            old_accs = data.get("accounts", [])
            new_accs = []
            for acc in old_accs:
                if isinstance(acc, str):
                    new_accs.append({"phone": acc, "token": ""})
                elif isinstance(acc, dict):
                    new_accs.append(acc)
            data["accounts"] = new_accs
            return data
    except Exception:
        return {
            "accounts": [],
            "source_id": "",
            "destination_ids": []
        }

def save_config(config: dict):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=4, ensure_ascii=False)
