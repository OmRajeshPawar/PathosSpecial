"""Load client profiles from clients/*.yaml."""

from __future__ import annotations

import yaml

from . import config
from .models import ClientProfile


def load_client(client_id: str) -> ClientProfile:
    path = config.CLIENTS_DIR / f"{client_id}.yaml"
    data = yaml.safe_load(path.read_text("utf-8"))
    return ClientProfile.model_validate(data)


def load_all_clients() -> list[ClientProfile]:
    return [
        load_client(p.stem)
        for p in sorted(config.CLIENTS_DIR.glob("*.yaml"))
    ]
