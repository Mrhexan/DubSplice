# DubSplice auf einem Server oder NAS, ohne Bildschirm. Anleitung: README, „Server und NAS“
FROM python:3.12-slim
RUN apt-get update -q && apt-get install -yq --no-install-recommends ffmpeg tesseract-ocr tesseract-ocr-deu && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-sprache.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-sprache.txt
COPY LICENSE DRITTANBIETER.txt DubSplice.pyw ./
COPY dubsplice dubsplice
# Einstellungen, Verlauf und geladene Sprachmodelle liegen im Datenordner und überstehen eine neue Fassung
RUN mkdir -p /daten/modelle /filme && chmod -R 777 /daten && ln -s /daten/modelle modelle
ENV APPDATA=/daten PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/daten
VOLUME /daten
EXPOSE 8765
ENTRYPOINT ["python", "-m", "dubsplice"]
CMD ["--listen", "0.0.0.0"]
