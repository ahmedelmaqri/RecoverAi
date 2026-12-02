FROM python:3.12-slim

WORKDIR /srv
COPY load.py ./

ENV PYTHONUNBUFFERED=1
CMD ["python", "load.py"]
