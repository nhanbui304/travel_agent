FROM python:3.11-slim

RUN useradd -m -u 1000 user

ENV HOME=/home/user \
	PATH="/home/user/.local/bin:$PATH" \
	PYTHONUNBUFFERED=1 \
	PYTHONPATH=/home/user/app/src

WORKDIR /home/user/app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=1000:1000 app.py ./
COPY --chown=1000:1000 src ./src
COPY --chown=1000:1000 .streamlit/config.toml ./.streamlit/config.toml
COPY --chown=1000:1000 scripts/hf_entrypoint.py ./scripts/hf_entrypoint.py

RUN mkdir -p /home/user/app/.streamlit && chown -R 1000:1000 /home/user/app/.streamlit

USER user

EXPOSE 7860

CMD ["python", "scripts/hf_entrypoint.py"]
