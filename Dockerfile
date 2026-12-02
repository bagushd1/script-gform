FROM python:3.12-slim

WORKDIR /app

COPY index.html server.py favicon.ico ./
COPY assets/icons ./assets/icons

ENV PORT=7860
ENV HOST=0.0.0.0
EXPOSE 7860

CMD ["python3", "server.py"]
