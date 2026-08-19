"""Hugging Face Spaces entrypoint. Kept to 10 lines on purpose -- all real
logic lives in hookline/. HF Spaces (Gradio SDK) requires this exact
filename at repo root."""

from hookline.ui import CUSTOM_CSS, build_app

app = build_app()

if __name__ == "__main__":
    app.launch(css=CUSTOM_CSS)
