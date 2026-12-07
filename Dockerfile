FROM python:3.11-slim

WORKDIR /app/staff-api

COPY staff-api/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY staff-api/ ./
COPY company-api/ /app/company-api/

EXPOSE 8080

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
