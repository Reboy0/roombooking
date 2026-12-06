FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn
COPY src ./src
ENV PYTHONPATH=/app/src ROOMBOOKING_DB=/data/roombooking.db
RUN mkdir -p /data
EXPOSE 5000
CMD ["sh", "-c", "python -m roombooking.seed && gunicorn -b 0.0.0.0:5000 'roombooking:create_app()'"]
