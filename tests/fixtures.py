from typing import Any


def make_app(**overrides: Any) -> dict[str, Any]:
    app: dict[str, Any] = {
        "id": "com.example.emu",
        "url": "https://github.com/example/emu",
        "author": "example",
        "name": "Example Emu",
        "additionalSettings": {},
        "categories": ["Emulator"],
        "overrideSource": "GitHub",
    }
    app.update(overrides)
    return app
